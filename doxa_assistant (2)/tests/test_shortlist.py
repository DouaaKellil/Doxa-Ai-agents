"""Gap: a rejected application cannot still be shortlisted."""
import json

import pytest

from app.llm import FakeLLM
from app.mock_backend import BackendError
from app.models import LLMReply, ToolCall, User
from app.service import AssistantService

SOFIA = User("sofia", "internal_evaluator")
RECRUITER = User("ines", "recruiter")


def call(name, **args):
    return ToolCall("c1", name, args)


def make(script):
    llm = FakeLLM(script)
    return AssistantService(llm, today="2026-12-21"), llm


def tool_results(svc, user):
    return [json.loads(m["content"]) for m in svc.history[user.id] if m["role"] == "tool"]


def test_rejected_application_cannot_be_shortlisted_at_proposal():
    svc, _ = make([
        LLMReply(tool_calls=[call(
            "shortlist_application", application_id="A-12", reason="strong profile",
        )]),
        LLMReply(text="That application was rejected and cannot be shortlisted."),
    ])
    out = svc.handle_message(RECRUITER, "Shortlist application A-12.")
    assert out["type"] == "message"
    result = tool_results(svc, RECRUITER)[0]
    assert result["error"] == "state"
    assert "REJECTED" in result["reason"]
    assert not svc.pending._items
    assert svc.backend.applications["A-12"]["status"] == "REJECTED"
    assert ("denied", "state") in [(e["event"], e["outcome"]) for e in svc.audit.events]


def test_new_application_can_be_shortlisted_after_confirmation():
    svc, _ = make([LLMReply(tool_calls=[call(
        "shortlist_application", application_id="A-11", reason="meets criteria",
    )])])
    out = svc.handle_message(RECRUITER, "Shortlist A-11.")
    assert out["type"] == "confirm"
    pid = out["cards"][0]["pending_id"]
    assert svc.backend.applications["A-11"]["status"] == "NEW"   # pending only
    assert svc.confirm(RECRUITER, pid)["type"] == "done"
    assert svc.backend.applications["A-11"]["status"] == "SHORTLISTED"


def test_application_rejected_after_proposal_cannot_be_shortlisted_at_confirm():
    svc, _ = make([LLMReply(tool_calls=[call(
        "shortlist_application", application_id="A-11", reason="meets criteria",
    )])])
    pid = svc.handle_message(RECRUITER, "Shortlist A-11.")["cards"][0]["pending_id"]
    svc.backend.applications["A-11"]["status"] = "REJECTED"
    out = svc.confirm(RECRUITER, pid)
    assert out["type"] == "error"
    assert out["code"] == "state"
    assert svc.backend.applications["A-11"]["status"] == "REJECTED"
    assert svc.audit.events[-1]["event"] == "denied_at_confirm"


def test_backend_also_refuses_rejected_application():
    svc, _ = make([])
    with pytest.raises(BackendError, match="rejected_application"):
        svc.backend.shortlist_application("A-12", "strong profile")


def test_shortlist_is_for_recruiter_only():
    svc, _ = make([
        LLMReply(tool_calls=[call(
            "shortlist_application", application_id="A-13", reason="meets criteria",
        )]),
        LLMReply(text="Only a recruiter can shortlist."),
    ])
    out = svc.handle_message(SOFIA, "Shortlist A-13.")
    assert out["type"] == "message"
    assert tool_results(svc, SOFIA)[0]["error"] == "role"
    assert svc.backend.applications["A-13"]["status"] == "NEW"

    svc, _ = make([LLMReply(tool_calls=[call(
        "shortlist_application", application_id="A-13", reason="meets criteria",
    )])])
    out = svc.handle_message(RECRUITER, "Shortlist A-13.")
    assert out["type"] == "confirm"
