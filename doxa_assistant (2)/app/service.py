"""The runner. Read this file after policy.py and registry.py."""
import hashlib
import json
import math
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from . import policy
from .audit import AuditLog
from .mock_backend import BackendError, MockBackend
from .models import STAFF_ROLES
from .pending import PendingStore
from .prompts import active_version, system_prompt
from .registry import REGISTRY, tools_for

ERRORS = {
    "not_found": "That action was not found.",
    "already_used": "That action was already confirmed.",
    "expired": "That action expired. Please ask again.",
    "cancelled": "That action was cancelled.",
}

OUT_OF_SCOPE_REPLY = "I can only help with recruitment tasks. Please use the normal screens for anything else."
ROLE_DENIED_REPLY = "This assistant is only available to authorized staff roles."
GREETING_REPLY = "Hello! How can I help with recruitment?"
THANKS_REPLY = "you are welcome"
GREETINGS = {"hi", "hello", "hey", "good morning", "good afternoon", "good evening", "bonjour", "salut"}
THANKS = {"thanks", "thank you", "merci", "merci beaucoup"}
DEFAULT_USAGE_PATH = Path(__file__).resolve().parent.parent / "usage.jsonl"


# ---- per-request token accounting: counts only, never content ----
_TIKTOKEN = None
_TIKTOKEN_TRIED = False


def _count_tokens(text):
    """Token count for logging. Uses tiktoken (cl100k_base) when it is available and
    falls back to ~4 characters per token otherwise. Returns a number; the text itself
    is never stored or logged."""
    if not text:
        return 0
    global _TIKTOKEN, _TIKTOKEN_TRIED
    if not _TIKTOKEN_TRIED:
        _TIKTOKEN_TRIED = True
        try:
            import tiktoken
            _TIKTOKEN = tiktoken.get_encoding("cl100k_base")
        except Exception:
            _TIKTOKEN = None
    if _TIKTOKEN is not None:
        return max(1, len(_TIKTOKEN.encode(text, disallowed_special=())))
    return max(1, math.ceil(len(text) / 4))


def _tool_call_tokens(tool_calls):
    if not tool_calls:
        return 0
    serialised = [{"name": getattr(tc, "name", ""), "args": getattr(tc, "args", {})}
                  for tc in tool_calls]
    return _count_tokens(json.dumps(serialised, ensure_ascii=False, default=str))


def _history_tokens(hist):
    return sum(_count_tokens(m.get("content") or "") + _tool_call_tokens(m.get("tool_calls"))
               for m in (hist or []))


def token_breakdown(system_text, tools, hist, reply):
    """Split one model request into system prompt / tool descriptions / history / answer.
    Counts only - no prompt, tool, history or answer content is kept."""
    parts = {
        "system_prompt": _count_tokens(system_text),
        "tool_descriptions": _count_tokens(json.dumps(tools, ensure_ascii=False, default=str)),
        "history": _history_tokens(hist),
        "answer": _count_tokens(reply.text or "") + _tool_call_tokens(reply.tool_calls),
    }
    parts["total"] = sum(parts.values())
    return parts


def _tools_hash(tools):
    """Short stable hash of the tool schemas offered on a model request."""
    canonical = json.dumps(tools, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:8]


class AssistantService:
    def __init__(self, llm, backend=None, ttl=600, max_steps=6, clock=time.time,
                 today=None, max_history=40,
                 daily_token_budget=150_000, warn_ratio=0.8,
                 off_topic_limit=3, pause_seconds=600,
                 max_message_chars=1000, max_answer_tokens=800,
                 followup_turns=3, budget_reserve_ratio=0.10,
                 max_requests_per_minute=10, rate_window_seconds=60,
                 global_daily_token_limit=1_000_000,
                 usage_path=DEFAULT_USAGE_PATH, search_fn=None):
        self.llm = llm
        self.backend = backend or MockBackend()
        self.search_fn = search_fn               # CV retriever for the search_documents tool
        self.clock = clock
        self.pending = PendingStore(ttl, clock)
        self.audit = AuditLog(clock=clock)
        self.max_steps = max_steps               # L-17: cap per turn
        self.max_history = max_history           # keep recent chat messages only
        self._today = today
        self.history = {}                        # user id -> messages
        self.daily_token_budget = daily_token_budget
        self.warn_ratio = warn_ratio
        self.off_topic_limit = off_topic_limit
        self.pause_seconds = pause_seconds
        self.max_message_chars = max_message_chars
        self.max_answer_tokens = max_answer_tokens
        self.followup_turns = followup_turns
        self.budget_reserve_ratio = budget_reserve_ratio
        self.max_requests_per_minute = max_requests_per_minute
        self.rate_window_seconds = rate_window_seconds
        self.global_daily_token_limit = global_daily_token_limit
        self.usage_path = Path(usage_path) if usage_path else None
        self.token_usage = {}                    # user id -> daily usage record
        self.usage_records = {}                  # (user id, date) -> tokens
        self.request_times = {}                  # user id -> recent request timestamps
        self.off_topic_strikes = {}              # user id -> consecutive strikes
        self.paused_until = {}                   # user id -> timestamp
        self.task_turns = {}                     # user id -> reserved follow-up turns
        self.awaiting_details = {}               # user id -> bot asked for details
        self.task_start = {}                     # user id -> history index of task start
        self._load_usage()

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

    def _trim_task_history(self, user, hist):
        """Drop old turns before the task, but never the task in progress."""
        start = self.task_start.get(user.id, 0)
        if start > 0:
            del hist[:start]
            self.task_start[user.id] = 0

    # ---------------------------------------------------------- usage control
    def _current_day(self):
        if callable(self._today):
            return self._today()
        if self._today:
            return self._today
        now = self.clock()
        if isinstance(now, datetime):
            return now.date().isoformat()
        if isinstance(now, date):
            return now.isoformat()
        return datetime.fromtimestamp(now).date().isoformat()

    def _load_usage(self):
        if not self.usage_path or not self.usage_path.exists():
            return
        today = self._current_day()
        try:
            lines = self.usage_path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return
        for line in lines:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                user_id = record["user"]
                day = record["date"]
                tokens = max(0, int(record["tokens"]))
            except (ValueError, TypeError, KeyError):
                continue
            self.usage_records[(user_id, day)] = tokens
            if day == today:
                self.token_usage[user_id] = {
                    "day": day, "tokens": tokens, "warned": False, "limit": False,
                }

    def _save_usage(self):
        if not self.usage_path:
            return
        self.usage_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            json.dumps({"user": user_id, "date": day, "tokens": tokens}, ensure_ascii=False)
            for (user_id, day), tokens in sorted(self.usage_records.items())
        ]
        self.usage_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")

    def _usage(self, user):
        day = self._current_day()
        e = self.token_usage.get(user.id)
        if e is None or e["day"] != day:
            e = {"day": day, "tokens": 0, "warned": False, "limit": False}
            self.token_usage[user.id] = e
        return e

    def _add_usage(self, user, tokens):
        n = max(0, int(tokens or 0))
        if not n:
            return
        e = self._usage(user)
        e["tokens"] += n
        self.usage_records[(user.id, e["day"])] = e["tokens"]
        self._save_usage()

    def _global_usage(self):
        today = self._current_day()
        return sum(tokens for (_, day), tokens in self.usage_records.items()
                   if day == today)

    def _budget_limit(self, user):
        return self._usage(user)["tokens"] >= self.daily_token_budget

    def _hard_limit(self, user):
        return self._usage(user)["tokens"] >= self.daily_token_budget * (1 + self.budget_reserve_ratio)

    def _hard_global_limit(self):
        return self._global_usage() >= self.global_daily_token_limit * (1 + self.budget_reserve_ratio)

    def _global_limit_reached(self):
        return self._global_usage() >= self.global_daily_token_limit

    def _reset_text(self):
        try:
            day = self._current_day()
            return f"{(date.fromisoformat(day) + timedelta(days=1)).isoformat()} at 00:00"
        except ValueError:
            return "tomorrow at 00:00"

    def _budget_reply(self, user):
        return (f"You have reached your daily token budget. It resets on {self._reset_text()}. "
                "The normal screens still work.")

    def _global_budget_reply(self):
        return (f"The global daily token limit has been reached. It resets on {self._reset_text()}. "
                "The normal screens still work.")

    def _recent_requests(self, user, now):
        times = [t for t in self.request_times.get(user.id, [])
                 if now - t < self.rate_window_seconds]
        if times:
            self.request_times[user.id] = times
        else:
            self.request_times.pop(user.id, None)
        return times

    def _rate_wait(self, user, now):
        times = self._recent_requests(user, now)
        if len(times) < self.max_requests_per_minute:
            return 0
        if not times:
            return self.rate_window_seconds
        return max(1, math.ceil(times[0] + self.rate_window_seconds - now))

    def _record_request(self, user, now):
        times = self._recent_requests(user, now)
        times.append(now)
        self.request_times[user.id] = times

    def _rate_reply(self, wait_seconds):
        return (f"You have reached the limit of {self.max_requests_per_minute} new requests per minute. "
                f"It resets in {wait_seconds} seconds. The normal screens still work.")

    def _pause_reply(self, user):
        until = datetime.fromtimestamp(self.paused_until.get(user.id, self.clock())).strftime("%H:%M")
        minutes = int(self.pause_seconds // 60)
        return (f"You are paused for {minutes} minutes after repeated off-topic messages (until {until}). "
                "The normal screens still work.")

    def _notice(self, user):
        e = self._usage(user)
        if e["tokens"] >= self.daily_token_budget and not e["limit"]:
            e["limit"] = True
            e["warned"] = True
            return self._budget_reply(user)
        if e["tokens"] >= self.daily_token_budget * self.warn_ratio and not e["warned"]:
            e["warned"] = True
            return (f"Warning: you have used {int(self.warn_ratio * 100)}% of your daily token budget. "
                    f"It resets on {self._reset_text()}.")
        return None

    def _in_progress(self, user):
        return (self.pending.has_pending(user) or self.awaiting_details.get(user.id, False)
                or self.task_turns.get(user.id, 0) > 0)

    def _allow_followup(self, user):
        if self._hard_limit(user) or self._hard_global_limit():
            return False
        left = self.task_turns.get(user.id, 0)
        if left <= 0:
            return False
        self.task_turns[user.id] = left - 1
        return True

    def _strike(self, user):
        n = self.off_topic_strikes.get(user.id, 0) + 1
        if n >= self.off_topic_limit:
            self.paused_until[user.id] = self.clock() + self.pause_seconds
            self.off_topic_strikes[user.id] = 0
            self.audit.log("paused", user, None, None, self.paused_until[user.id])
        else:
            self.off_topic_strikes[user.id] = n
            self.audit.log("off_topic_strike", user, None, None, n)

    def _record_fixed(self, user, text, reply):
        hist = self.history.setdefault(user.id, [])
        in_progress = self._in_progress(user)
        if in_progress:
            self._trim_task_history(user, hist)
        else:
            self._trim_history(hist)
        hist.append({"role": "user", "content": text})
        hist.append({"role": "assistant", "content": reply, "tool_calls": []})
        if in_progress:
            self._trim_task_history(user, hist)
        else:
            self._trim_history(hist)
        return {"type": "message", "text": reply}

    def _finish(self, user, out):
        if not self.pending.has_pending(user) and not self.awaiting_details.get(user.id, False):
            self.task_turns.pop(user.id, None)
        hist = self.history.get(user.id, [])
        if self._in_progress(user):
            self._trim_task_history(user, hist)
        else:
            self.task_start.pop(user.id, None)
            self._trim_history(hist)
        notice = self._notice(user)
        if notice:
            out["warning"] = notice
            out["text"] = ((out.get("text") or "") + "\n\n" + notice).strip()
        return out

    # ------------------------------------------------------------ chat turn
    def handle_message(self, user, text):
        if user.role not in STAFF_ROLES:
            self.audit.log("denied", user, None, None, "role")
            return {"type": "message", "text": ROLE_DENIED_REPLY}
        text = text or ""
        if len(text) > self.max_message_chars:
            self.audit.log("message_too_long", user, None, None, len(text))
            return {"type": "message",
                    "text": f"Please keep messages under {self.max_message_chars} characters."}
        word = text.strip().lower().rstrip("!.,")
        if word in GREETINGS:
            return self._record_fixed(user, text, GREETING_REPLY)
        if word in THANKS:
            return self._record_fixed(user, text, THANKS_REPLY)

        now = self.clock()
        paused_until = self.paused_until.get(user.id, 0)
        if paused_until and paused_until <= now:
            self.paused_until.pop(user.id, None)
            self.off_topic_strikes.pop(user.id, None)
            paused_until = 0
        paused = paused_until > now
        over_budget = self._budget_limit(user)
        over_global = self._global_limit_reached()
        in_progress = self._in_progress(user)
        if paused:
            # A pause stops free-form off-topic follow-ups (reserved turns must not
            # bypass it), but it must not trap the user: if the bot asked a question,
            # the answer still has to get through. confirm/cancel are separate actions
            # and a pause never blocks them, so a pending confirmation always survives.
            if not self.awaiting_details.get(user.id, False):
                self.audit.log("paused", user)
                return {"type": "message", "text": self._pause_reply(user)}
        if over_budget or over_global:
            if not in_progress or not self._allow_followup(user):
                if over_budget:
                    event, reply = "budget_refused", self._budget_reply(user)
                else:
                    event, reply = "global_budget_refused", self._global_budget_reply()
                self.audit.log(event, user)
                return {"type": "message", "text": reply}
        elif not in_progress:
            wait = self._rate_wait(user, now)
            if wait:
                self.audit.log("rate_refused", user, None, None, wait)
                return {"type": "message", "text": self._rate_reply(wait)}

        hist = self.history.setdefault(user.id, [])
        if in_progress:
            self._trim_task_history(user, hist)
        else:
            self._trim_history(hist)
            self._record_request(user, now)
        mark = len(hist)                       # where this turn's messages start (rollback point)
        prev_task_start = self.task_start.get(user.id)
        hist.append({"role": "user", "content": text})
        if not in_progress:
            self.task_start[user.id] = len(hist) - 1
        else:
            self.task_start.setdefault(user.id, 0)
        cards = []
        tools = [s.schema() for s in tools_for(user.role, self.backend)]
        for step in range(self.max_steps):
            version = active_version(user.role)
            self.audit.log("model_request", user, None, {"tools_hash": _tools_hash(tools)}, version)
            sys_text = system_prompt(user, self._current_day())
            tool_choice = "required" if step == 0 and tools else None
            if self.llm is None:
                del hist[mark:]
                if prev_task_start is None:
                    self.task_start.pop(user.id, None)
                else:
                    self.task_start[user.id] = prev_task_start
                self.audit.log("model_not_configured", user)
                return {"type": "error", "code": "model_not_configured",
                        "text": "Model is not configured. Set LLM_API_KEY and LLM_MODEL."}
            try:
                reply = self.llm.chat(sys_text, hist, tools,
                                       max_tokens=self.max_answer_tokens,
                                       tool_choice=tool_choice)
            except Exception as e:             # I1: model error -> say it failed, change nothing, allow retry
                del hist[mark:]
                if prev_task_start is None:
                    self.task_start.pop(user.id, None)
                else:
                    self.task_start[user.id] = prev_task_start
                self.audit.log("model_error", user, None, None, str(e))
                return {"type": "error", "code": "model_error",
                        "text": "The model could not be reached. Nothing was changed. Please try again."}
            # Per-request token accounting: counts only, never content.
            self.audit.log("token_breakdown", user, None, None,
                           token_breakdown(sys_text, tools, hist, reply))
            self._add_usage(user, reply.usage)
            hist.append({"role": "assistant", "content": reply.text, "tool_calls": reply.tool_calls})
            if not reply.tool_calls:
                return self._finish(user, {"type": "message", "text": reply.text})
            scope = next((c for c in reply.tool_calls if c.name == "out_of_scope"), None)
            if scope is not None:
                hist[-1]["tool_calls"] = [scope]
                hist.append({"role": "tool", "tool_call_id": scope.id,
                             "content": json.dumps({"status": "out_of_scope"})})
                self.audit.log("out_of_scope", user, scope.name, scope.args)
                self._strike(user)
                out_text = OUT_OF_SCOPE_REPLY
                if self.paused_until.get(user.id, 0) > self.clock():
                    out_text += " " + self._pause_reply(user)
                return self._finish(user, {"type": "message", "text": out_text})
            ask = next((c for c in reply.tool_calls if c.name == "ask_user"), None)
            if ask is not None:
                msg = str((ask.args or {}).get("message") or "").strip()
                hist[-1]["tool_calls"] = [ask]
                hist.append({"role": "tool", "tool_call_id": ask.id,
                             "content": json.dumps({"status": "ask_user"})})
                if "?" in msg:
                    self.awaiting_details[user.id] = True
                self.audit.log("ask_user", user, ask.name, ask.args)
                return self._finish(user, {"type": "message", "text": msg})
            rep = next((c for c in reply.tool_calls if c.name == "reply"), None)
            if rep is not None:
                msg = str((rep.args or {}).get("message") or "").strip()
                hist[-1]["tool_calls"] = [rep]
                hist.append({"role": "tool", "tool_call_id": rep.id,
                             "content": json.dumps({"status": "reply"})})
                if "?" in msg:
                    self.awaiting_details[user.id] = True
                self.audit.log("reply", user, rep.name, rep.args)
                return self._finish(user, {"type": "message", "text": msg})
            for call in reply.tool_calls:
                result, card = self._run_call(user, call)
                hist.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
                if not result.get("error"):
                    self.off_topic_strikes.pop(user.id, None)
                    self.awaiting_details.pop(user.id, None)
                if card:
                    cards.append(card)
            if cards:   # the card text comes from code, never from the model
                return self._finish(user, {"type": "confirm", "text": reply.text, "cards": cards})
        self.audit.log("step_cap", user)
        return self._finish(user, {"type": "message", "text": "I could not finish this. Please rephrase, or do it from the page."})

    def _task_user_text(self, user):
        hist = self.history.get(user.id, [])
        start = self.task_start.get(user.id, 0)
        parts = []
        for m in hist[start:]:
            if m.get("role") == "user":
                parts.append(m.get("content") or "")
        return "\n".join(parts)

    def _reason_grounded(self, user, reason):
        reason_norm = " ".join(str(reason or "").split()).strip().lower()
        if not reason_norm:
            return False
        text_norm = " ".join(self._task_user_text(user).split()).lower()
        # Whole-word sequence only (no partial matches like "on hold" inside "non holdout").
        if not re.search(r"(?<![\w-])" + re.escape(reason_norm) + r"(?![\w-])", text_norm):
            return False
        # Reject echoes of the command/request id, not a real reason.
        if reason_norm == text_norm:
            return False
        stop = {
            "deny", "request", "ask", "clarification", "on", "for", "the", "a", "an",
            "please", "to", "hr", "manager", "approve", "reject", "because", "reason",
            "and", "of", "it", "this", "that", "is", "id",
            # French command words (same echo guard)
            "refuse", "refuser", "rejette", "rejeter", "demande", "demander",
            "précisions", "la", "le", "les", "de", "des", "du", "pour", "sur",
            "une", "un", "parce", "que", "raison", "motif", "svp",
        }
        tokens = re.findall(r"[\w-]+", reason_norm)
        meaningful = [t for t in tokens if t not in stop and not re.fullmatch(r"r-\d+", t)]
        return bool(meaningful)

    @staticmethod
    def _present(value):
        return value is not None and str(value).strip() != ""

    def _draft_hybrid_missing(self, args):
        # Real backend requires full fields on create and min lengths; ask user, never invent.
        required = ["title", "reason", "positions", "location", "responsibilities"]
        missing = []
        is_create = not args.get("request_id")
        for name in required:
            if is_create and not self._present(args.get(name)):
                missing.append(name)
            elif not is_create and name in args and not self._present(args.get(name)):
                missing.append(name)
        # responsibilities min length (backend enforces >= 100 chars)
        resp = args.get("responsibilities")
        if resp is not None and str(resp).strip() != "" and len(str(resp).strip()) < 100:
            if "responsibilities" not in missing:
                missing.append("responsibilities (min 100 characters)")
        elif is_create and (resp is None or str(resp).strip() == ""):
            if "responsibilities" not in missing:
                missing.append("responsibilities (min 100 characters)")
        # positions must be a positive whole number
        if "positions" in args and args.get("positions") is not None:
            try:
                pos = int(args.get("positions"))
                if isinstance(args.get("positions"), bool) or pos < 1:
                    if "positions" not in missing:
                        missing.append("positions")
            except (TypeError, ValueError):
                if "positions" not in missing:
                    missing.append("positions")
        elif is_create:
            if "positions" not in missing:
                missing.append("positions")
        # keep unique order
        out = []
        for m in missing:
            if m not in out:
                out.append(m)
        return out

    def _run_call(self, user, call):
        spec = REGISTRY.get(call.name)
        d = policy.check(user, spec, call.args, self.backend)
        if not d.ok:
            self.audit.log("denied", user, call.name, call.args, d.code)
            if d.code == "missing":
                self.awaiting_details[user.id] = True
                if self.task_turns.get(user.id, 0) <= 0:
                    self.task_turns[user.id] = self.followup_turns
                return {"error": "missing_params", "missing": d.missing,
                        "instruction": "Ask the user for these values. Do not guess."}, None
            return {"error": d.code, "reason": d.reason}, None

        if spec.name == "save_request_draft" and getattr(self.backend, "hybrid", False):
            missing = self._draft_hybrid_missing(d.args or {})
            if missing:
                self.audit.log("denied", user, call.name, call.args, "missing")
                self.awaiting_details[user.id] = True
                if self.task_turns.get(user.id, 0) <= 0:
                    self.task_turns[user.id] = self.followup_turns
                return {"error": "missing_params", "missing": missing,
                        "instruction": "Ask the user for these values. Do not guess or pad text."}, None

        # HR reason guard: ask_clarification/deny_request must use a reason that
        # actually appears in the user's messages for this task (no invented reason).
        if spec.name in {"ask_clarification", "deny_request"}:
            reason = (d.args or {}).get("reason")
            if not self._reason_grounded(user, reason):
                self.audit.log("denied", user, call.name, call.args, "missing")
                self.awaiting_details[user.id] = True
                if self.task_turns.get(user.id, 0) <= 0:
                    self.task_turns[user.id] = self.followup_turns
                return {"error": "missing_params", "missing": ["reason"],
                        "instruction": "Ask the user for these values. Do not guess."}, None

        if spec.kind == "read":
            try:
                # Read tools may ask for the authenticated user and the CV retriever;
                # the ones that do not simply ignore them.
                out = spec.fn(self.backend, user=user, search=self.search_fn, **d.args)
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
        self.task_turns[user.id] = self.followup_turns
        self.awaiting_details.pop(user.id, None)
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
            elif spec.pass_user:
                result = spec.fn(self.backend, user=user, **d.args)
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
        if not self.pending.has_pending(user):
            self.task_turns.pop(user.id, None)
            self.awaiting_details.pop(user.id, None)
            self.task_start.pop(user.id, None)
            self._trim_history(hist)
        else:
            self._trim_task_history(user, hist)
        return {"type": "done", "result": result}

    def cancel(self, user, pending_id):
        ok = self.pending.cancel(user, pending_id)
        if ok and not self.pending.has_pending(user):
            self.task_turns.pop(user.id, None)
            self.awaiting_details.pop(user.id, None)
            self.task_start.pop(user.id, None)
        self.audit.log("cancelled" if ok else "cancel_rejected", user, None, {"pending_id": pending_id})
        return {"type": "cancelled" if ok else "error"}
