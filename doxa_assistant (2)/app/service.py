"""The runner. Read this file after policy.py and registry.py."""
import json
import time
from datetime import date

from . import policy
from .audit import AuditLog
from .mock_backend import BackendError, MockBackend
from .pending import PendingStore
from .prompts import system_prompt
from .registry import REGISTRY, tools_for

ERRORS = {
    "not_found": "That action was not found.",
    "already_used": "That action was already confirmed.",
    "expired": "That action expired. Please ask again.",
    "cancelled": "That action was cancelled.",
}


class AssistantService:
    def __init__(self, llm, backend=None, ttl=600, max_steps=6, clock=time.time,
                 today=None, max_history=40):
        self.llm = llm
        self.backend = backend or MockBackend()
        self.pending = PendingStore(ttl, clock)
        self.audit = AuditLog(clock=clock)
        self.max_steps = max_steps               # L-17: cap per turn
        self.max_history = max_history           # keep recent chat messages only
        self.today = today or date.today().isoformat()
        self.history = {}                        # user id -> messages

    def _trim_history(self, hist):
        """Bound conversation growth without leaving orphan tool messages."""
        limit = self.max_history
        if not limit or limit <= 0 or len(hist) <= limit:
            return
        hist[:] = hist[-limit:]
        while hist and hist[0].get("role") == "tool":
            hist.pop(0)
        while hist and hist[0].get("role") == "assistant" and hist[0].get("tool_calls"):
            hist.pop(0)
            while hist and hist[0].get("role") == "tool":
                hist.pop(0)

    # ------------------------------------------------------------ chat turn
    def handle_message(self, user, text):
        hist = self.history.setdefault(user.id, [])
        hist.append({"role": "user", "content": text})
        self._trim_history(hist)
        cards = []
        tools = [s.schema() for s in tools_for(user.role)]
        for _ in range(self.max_steps):
            reply = self.llm.chat(system_prompt(user, self.today), hist, tools)
            hist.append({"role": "assistant", "content": reply.text, "tool_calls": reply.tool_calls})
            if not reply.tool_calls:
                self._trim_history(hist)
                return {"type": "message", "text": reply.text}
            for call in reply.tool_calls:
                result, card = self._run_call(user, call)
                hist.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
                if card:
                    cards.append(card)
            if cards:   # the card text comes from code, never from the model
                self._trim_history(hist)
                return {"type": "confirm", "text": reply.text, "cards": cards}
        self.audit.log("step_cap", user)
        self._trim_history(hist)
        return {"type": "message", "text": "I could not finish this. Please rephrase, or do it from the page."}

    def _run_call(self, user, call):
        spec = REGISTRY.get(call.name)
        d = policy.check(user, spec, call.args, self.backend)
        if not d.ok:
            self.audit.log("denied", user, call.name, call.args, d.code)
            if d.code == "missing":
                return {"error": "missing_params", "missing": d.missing,
                        "instruction": "Ask the user for these values. Do not guess."}, None
            return {"error": d.code, "reason": d.reason}, None

        if spec.kind == "read":
            try:
                out = spec.fn(self.backend, **d.args)
            except BackendError as e:
                self.audit.log("read_error", user, call.name, d.args, str(e))
                return {"error": str(e)}, None
            self.audit.log("read", user, call.name, d.args, "ok")
            return {"data": out}, None

        plan = None
        if spec.plan_fn:
            try:
                plan = spec.plan_fn(self.backend, d.args)
            except BackendError as e:
                self.audit.log("plan_error", user, spec.name, d.args, str(e))
                return {"error": str(e)}, None
        summary = spec.summary_fn(d.args, plan) if spec.summary_fn else spec.summary.format(**d.args)
        p = self.pending.create(user, spec.name, d.args, summary, plan=plan)
        self.audit.log("pending_created", user, spec.name, d.args, p.id)
        card = {"pending_id": p.id, "summary": p.summary, "risk": spec.risk}
        if plan is not None:
            card["details"] = plan.get("changes", plan)
        return ({"status": "pending_confirmation",
                 "note": "NOT executed. The user must confirm on the card."},
                card)

    # ------------------------------------------------------ confirm / cancel
    def confirm(self, user, pending_id):
        action, err = self.pending.take(user, pending_id)
        if err:
            self.audit.log("confirm_rejected", user, None, {"pending_id": pending_id}, err)
            return {"type": "error", "code": err, "text": ERRORS.get(err, "Not possible.")}
        spec = REGISTRY[action.tool]
        d = policy.check(user, spec, action.args, self.backend)   # re-check at execution time
        if not d.ok:
            self.audit.log("denied_at_confirm", user, spec.name, action.args, d.code)
            return {"type": "error", "code": d.code, "text": d.reason}
        try:
            if spec.apply_fn:
                result = spec.apply_fn(self.backend, d.args, action.plan)
            else:
                result = spec.fn(self.backend, **d.args)
        except BackendError as e:
            self.audit.log("exec_error", user, spec.name, d.args, str(e))
            return {"type": "error", "code": str(e), "text": f"The change failed: {e}"}
        self.audit.log("executed", user, spec.name, d.args, action.id)
        # code-generated event so the model knows the result on the next turn
        hist = self.history.setdefault(user.id, [])
        hist.append(
            {"role": "user", "content": f"(system event) Action {action.id} was confirmed and executed: {json.dumps(result)}"})
        self._trim_history(hist)
        return {"type": "done", "result": result}

    def cancel(self, user, pending_id):
        ok = self.pending.cancel(user, pending_id)
        self.audit.log("cancelled" if ok else "cancel_rejected", user, None, {"pending_id": pending_id})
        return {"type": "cancelled" if ok else "error"}
