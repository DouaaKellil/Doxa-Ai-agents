"""Step 4 tests: policy and registry rules for manager and hr tools."""
import json

import pytest

from app.llm import FakeLLM
from app.mock_backend import MockBackend
from app.models import LLMReply, ToolCall, User
from app.policy import check
from app.registry import REGISTRY, tools_for
from app.service import AssistantService

NADIA = User("nadia", "manager")
KARIM = User("karim", "manager")
HANANE = User("hanane", "hr")
INES = User("ines", "recruiter")
SOFIA = User("sofia", "internal_evaluator")
MEHDI = User("mehdi", "assessor")

MANAGER_TOOLS = {
    "save_request_draft",
    "submit_request",
    "get_my_requests",
    "give_candidate_opinion",
}
HR_TOOLS = {
    "list_requests",
    "approve_request",
    "ask_clarification",
    "deny_request",
    "get_request_history",
}
ALL_NEW_TOOLS = MANAGER_TOOLS | HR_TOOLS
STAFF_USERS = {
    "manager": NADIA,
    "hr": HANANE,
    "recruiter": INES,
    "internal_evaluator": SOFIA,
    "assessor": MEHDI,
}

SAMPLE_ARGS = {
    "save_request_draft": {"title": "ML Engineer"},
    "submit_request": {"request_id": "R-1"},
    "get_my_requests": {},
    "give_candidate_opinion": {"application_id": "A-15", "opinion": "Strong SQL."},
    "list_requests": {},
    "approve_request": {"request_id": "R-2"},
    "ask_clarification": {"request_id": "R-2", "reason": "Add salary band"},
    "deny_request": {"request_id": "R-2", "reason": "Budget frozen"},
    "get_request_history": {"request_id": "R-2"},
}


def call(name, **args):
    return ToolCall("c1", name, args)


def make(script):
    llm = FakeLLM(script)
    return AssistantService(llm, backend=MockBackend(now="2026-12-21T10:00:00"), today="2026-12-21"), llm


def tool_results(svc, user):
    return [json.loads(m["content"]) for m in svc.history[user.id] if m["role"] == "tool"]


def test_tools_for_role_isolation():
    assert {s.name for s in tools_for("manager")} == MANAGER_TOOLS | {"ask_user", "reply"}
    assert {s.name for s in tools_for("hr")} == HR_TOOLS | {"ask_user", "reply"}
    for role in ("recruiter", "internal_evaluator", "assessor"):
        names = {s.name for s in tools_for(role)}
        assert not (names & ALL_NEW_TOOLS), role
    # No final hiring decision tool exists for any role.
    for name in REGISTRY:
        assert "hire" not in name and "final_decision" not in name


@pytest.mark.parametrize("tool_name", sorted(ALL_NEW_TOOLS))
def test_wrong_role_denied_for_every_new_tool(tool_name):
    spec = REGISTRY[tool_name]
    allowed_roles = spec.roles
    for role, user in STAFF_USERS.items():
        if role in allowed_roles:
            continue
        decision = check(user, spec, SAMPLE_ARGS[tool_name], MockBackend(now="2026-12-21T10:00:00"))
        assert not decision.ok, (tool_name, role)
        assert decision.code == "role", (tool_name, role)


@pytest.mark.parametrize("tool_name", sorted(ALL_NEW_TOOLS))
def test_model_chosen_manager_id_or_hr_id_rejected_as_bad_args(tool_name):
    spec = REGISTRY[tool_name]
    assert "manager_id" not in spec.properties
    assert "hr_id" not in spec.properties
    user = STAFF_USERS[next(iter(spec.roles))]
    b = MockBackend(now="2026-12-21T10:00:00")

    for spoof in ({"manager_id": "karim"}, {"hr_id": "other-hr"}):
        args = {**SAMPLE_ARGS[tool_name], **spoof}
        decision = check(user, spec, args, b)
        assert not decision.ok, (tool_name, spoof)
        assert decision.code == "bad_args", (tool_name, spoof)


def test_manager_cannot_access_another_managers_request_or_application():
    svc, _ = make([
        LLMReply(tool_calls=[call("save_request_draft", request_id="R-4", title="Hijack")]),
        LLMReply(tool_calls=[call("submit_request", request_id="R-4")]),
        LLMReply(tool_calls=[call("give_candidate_opinion", application_id="A-14", opinion="Nope")]),
        LLMReply(text="Denied."),
    ])
    svc.handle_message(NADIA, "Access Karim's records")
    r1, r2, r3 = tool_results(svc, NADIA)

    assert r1["error"] == "scope"
    assert r2["error"] == "scope"
    assert r3["error"] == "precondition"
    assert not svc.pending._items


def test_wrong_state_denied_for_request_and_opinion_tools():
    b = MockBackend(now="2026-12-21T10:00:00")
    assert check(NADIA, REGISTRY["submit_request"], {"request_id": "R-2"}, b).code == "state"
    assert check(NADIA, REGISTRY["save_request_draft"], {"request_id": "R-2", "title": "X"}, b).code == "state"
    assert check(NADIA, REGISTRY["give_candidate_opinion"], {"application_id": "A-13", "opinion": "X"}, b).code == "state"
    assert check(HANANE, REGISTRY["approve_request"], {"request_id": "R-1"}, b).code == "state"
    assert check(HANANE, REGISTRY["approve_request"], {"request_id": "R-5"}, b).code == "state"
    assert check(HANANE, REGISTRY["ask_clarification"], {"request_id": "R-4", "reason": "Why"}, b).code == "state"
    assert check(HANANE, REGISTRY["deny_request"], {"request_id": "R-3", "reason": "No"}, b).code == "state"


def test_hr_blank_reason_denied_at_policy():
    b = MockBackend(now="2026-12-21T10:00:00")
    assert check(HANANE, REGISTRY["ask_clarification"], {"request_id": "R-2", "reason": "   "}, b).code == "precondition"
    assert check(HANANE, REGISTRY["deny_request"], {"request_id": "R-2", "reason": "   "}, b).code == "precondition"


def test_manager_reads_and_writes_forced_to_own_id_with_confirmation():
    svc, _ = make([
        LLMReply(tool_calls=[call("get_my_requests")]),
        LLMReply(tool_calls=[call("save_request_draft", title="SRE", learnable_skills=["go"])]),
    ])
    out = svc.handle_message(NADIA, "Show my requests and start an SRE draft")
    assert out["type"] == "confirm"
    listed = tool_results(svc, NADIA)[0]["data"]
    assert listed and {r["manager_id"] for r in listed} == {"nadia"}

    card = out["cards"][0]
    assert "draft" in card["summary"].lower()
    done = svc.confirm(NADIA, card["pending_id"])
    assert done["type"] == "done"
    assert done["result"]["manager_id"] == "nadia"
    assert done["result"]["learnable_skills"] == ["go"]
    assert done["result"]["status"] == "DRAFT"


def test_stale_confirmation_rejected_after_state_change():
    # HR proposes approving R-2, then R-2 is denied before confirm.
    svc, _ = make([
        LLMReply(tool_calls=[call("approve_request", request_id="R-2", reason="Looks good")]),
    ])
    out = svc.handle_message(HANANE, "Approve R-2")
    assert out["type"] == "confirm"
    pid = out["cards"][0]["pending_id"]

    # State changes externally before confirmation.
    svc.backend.deny_request("R-2", "other-hr", "Headcount frozen")
    res = svc.confirm(HANANE, pid)

    assert res["type"] == "error"
    assert res["code"] == "state"
    assert svc.backend.get_request("R-2")["status"] == "DENIED"


def test_stale_confirmation_rejected_after_ownership_change():
    svc, _ = make([
        LLMReply(tool_calls=[call("submit_request", request_id="R-1")]),
    ])
    out = svc.handle_message(NADIA, "Submit R-1")
    assert out["type"] == "confirm"
    pid = out["cards"][0]["pending_id"]

    svc.backend.requests["R-1"]["manager_id"] = "karim"
    res = svc.confirm(NADIA, pid)

    assert res["type"] == "error"
    assert res["code"] == "scope"
    assert svc.backend.get_request("R-1")["status"] == "DRAFT"


def test_hr_confirm_records_authenticated_hr_id_in_history():
    svc, _ = make([
        LLMReply(tool_calls=[call("ask_clarification", request_id="R-2", reason="Need timeline")]),
    ])
    out = svc.handle_message(HANANE, "Ask Nadia for timeline on R-2. Reason: Need timeline")
    assert out["type"] == "confirm"
    assert "NEEDS_INFO" in out["cards"][0]["summary"]
    assert "Need timeline" in out["cards"][0]["summary"]

    done = svc.confirm(HANANE, out["cards"][0]["pending_id"])
    assert done["type"] == "done"
    assert done["result"]["status"] == "NEEDS_INFO"
    last = svc.backend.get_request_history("R-2")[-1]
    assert last["actor"] == "hanane"
    assert last["role"] == "hr"
    assert last["reason"] == "Need timeline"


def test_manager_opinion_confirmation_and_advisory_summary():
    svc, _ = make([
        LLMReply(tool_calls=[call("give_candidate_opinion", application_id="A-15", opinion="Great fit")]),
    ])
    out = svc.handle_message(NADIA, "Record my opinion on A-15")
    assert out["type"] == "confirm"
    assert "advisory" in out["cards"][0]["summary"].lower()

    done = svc.confirm(NADIA, out["cards"][0]["pending_id"])
    assert done["type"] == "done"
    assert done["result"]["manager_id"] == "nadia"
    assert done["result"]["advisory"] is True
    assert svc.backend.get_application("A-15")["status"] == "SHORTLISTED"


def test_hr_ask_clarification_and_deny_without_reason_ask_and_never_invent():
    for tool_name in ("ask_clarification", "deny_request"):
        svc, _ = make([
            LLMReply(tool_calls=[call(tool_name, request_id="R-2")]),
            LLMReply(text="What reason should I record?"),
        ])
        out = svc.handle_message(HANANE, f"{tool_name} R-2")
        res = tool_results(svc, HANANE)[0]

        assert out["type"] == "message"
        assert "?" in out["text"]
        assert res["error"] == "missing_params"
        assert res["missing"] == ["reason"]
        assert "Do not guess" in res["instruction"]
        assert svc.awaiting_details[HANANE.id] is True
        assert not svc.pending._items
        assert svc.backend.get_request("R-2")["status"] == "SUBMITTED"


def test_manager_cannot_edit_or_resubmit_denied_or_approved_request():
    # R-4 is APPROVED and R-5 is DENIED, both owned by KARIM.
    for rid, expected_state in (("R-4", "APPROVED"), ("R-5", "DENIED")):
        b = MockBackend(now="2026-12-21T10:00:00")
        assert check(KARIM, REGISTRY["save_request_draft"], {"request_id": rid, "title": "Edited"}, b).code == "state"
        assert check(KARIM, REGISTRY["submit_request"], {"request_id": rid}, b).code == "state"

        svc, _ = make([
            LLMReply(tool_calls=[call("save_request_draft", request_id=rid, title="Edited")]),
            LLMReply(tool_calls=[call("submit_request", request_id=rid)]),
            LLMReply(text=f"{rid} is {expected_state} and cannot be changed."),
        ])
        before_title = svc.backend.get_request(rid)["title"]
        before_history = len(svc.backend.get_request_history(rid))

        out = svc.handle_message(KARIM, f"Edit and resubmit {rid}")
        r1, r2 = tool_results(svc, KARIM)

        assert out["type"] == "message"
        assert r1["error"] == "state"
        assert r2["error"] == "state"
        assert not svc.pending._items
        assert svc.backend.get_request(rid)["status"] == expected_state
        assert svc.backend.get_request(rid)["title"] == before_title
        assert len(svc.backend.get_request_history(rid)) == before_history
