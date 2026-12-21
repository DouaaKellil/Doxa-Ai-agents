"""Gap: apply must recheck evaluator and candidate availability."""
from app.llm import FakeLLM
from app.models import LLMReply, ToolCall, User
from app.service import AssistantService

SOFIA = User("sofia", "internal_evaluator")


def call(name, **args):
    return ToolCall("c1", name, args)


def make(script):
    llm = FakeLLM(script)
    return AssistantService(llm, today="2026-12-21"), llm


def propose(svc, text="do it"):
    out = svc.handle_message(SOFIA, text)
    assert out["type"] == "confirm"
    return out["cards"][0]["pending_id"]


def test_reschedule_rechecks_evaluator_availability_at_confirm():
    svc, _ = make([LLMReply(tool_calls=[call(
        "reschedule_interview", interview_id="I-1",
        new_slot="2026-12-22T16:00", reason="assessor busy",
    )])])
    pid = propose(svc)
    # Between proposal and confirmation, Mehdi gets another interview at 16:00.
    svc.backend.interviews["I-9"] = {
        "candidate": "C-99", "assessor": "mehdi",
        "slot": "2026-12-22T16:00", "status": "SCHEDULED",
    }
    out = svc.confirm(SOFIA, pid)
    assert out["type"] == "error"
    assert out["code"] == "precondition"
    assert svc.backend.interviews["I-1"]["slot"] == "2026-12-22T14:00"
    assert svc.backend.outbox == []
    assert svc.audit.events[-1]["event"] == "denied_at_confirm"


def test_reschedule_rechecks_candidate_availability_at_confirm():
    svc, _ = make([LLMReply(tool_calls=[call(
        "reschedule_interview", interview_id="I-1",
        new_slot="2026-12-22T16:00", reason="assessor busy",
    )])])
    pid = propose(svc)
    # The same candidate gets another interview at 16:00 with a different assessor.
    svc.backend.interviews["I-9"] = {
        "candidate": "C-11", "assessor": "lina",
        "slot": "2026-12-22T16:00", "status": "SCHEDULED",
    }
    out = svc.confirm(SOFIA, pid)
    assert out["type"] == "error"
    assert out["code"] == "precondition"
    assert svc.backend.interviews["I-1"]["slot"] == "2026-12-22T14:00"
    assert svc.backend.outbox == []


def test_reassign_rechecks_evaluator_availability_at_confirm():
    svc, _ = make([LLMReply(tool_calls=[call(
        "reassign_interview", interview_id="I-1",
        new_assessor_id="lina", reason="mehdi absent",
    )])])
    pid = propose(svc)
    svc.backend.interviews["I-9"] = {
        "candidate": "C-99", "assessor": "lina",
        "slot": "2026-12-22T14:00", "status": "SCHEDULED",
    }
    out = svc.confirm(SOFIA, pid)
    assert out["type"] == "error"
    assert out["code"] == "precondition"
    assert svc.backend.interviews["I-1"]["assessor"] == "mehdi"


def test_replan_applies_all_changes_or_none_on_evaluator_conflict():
    svc, _ = make([LLMReply(tool_calls=[call(
        "replan_evaluator_interviews",
        evaluator_id="mehdi", withdrawn="true", reason="withdrew",
    )])])
    pid = propose(svc, "Mehdi withdrew completely.")
    # I-1 could still go to Lina, but I-2's slot is now taken: nothing must be applied.
    svc.backend.interviews["I-9"] = {
        "candidate": "C-99", "assessor": "lina",
        "slot": "2026-12-22T15:00", "status": "SCHEDULED",
    }
    out = svc.confirm(SOFIA, pid)
    assert out["type"] == "error"
    assert out["code"] == "evaluator_unavailable:I-2"
    assert svc.backend.interviews["I-1"]["assessor"] == "mehdi"
    assert svc.backend.interviews["I-2"]["assessor"] == "mehdi"
    assert svc.backend.outbox == []
    assert svc.audit.events[-1]["event"] == "exec_error"


def test_replan_rechecks_candidate_availability_at_confirm():
    svc, _ = make([LLMReply(tool_calls=[call(
        "replan_evaluator_interviews",
        evaluator_id="mehdi",
        unavailable_from="2026-12-22T14:00",
        unavailable_until="2026-12-22T15:00",
        reason="absent for one hour",
    )])])
    # Lina is busy at 14:00, so the plan proposes 16:00 for I-1.
    svc.backend.interviews["I-9"] = {
        "candidate": "C-99", "assessor": "lina",
        "slot": "2026-12-22T14:00", "status": "SCHEDULED",
    }
    pid = propose(svc, "Mehdi is absent 14:00-15:00.")
    # Before confirmation, candidate C-11 becomes busy at the proposed 16:00.
    svc.backend.interviews["I-10"] = {
        "candidate": "C-11", "assessor": "lina",
        "slot": "2026-12-22T16:00", "status": "SCHEDULED",
    }
    out = svc.confirm(SOFIA, pid)
    assert out["type"] == "error"
    assert out["code"] == "candidate_unavailable:I-1"
    itv = svc.backend.interviews["I-1"]
    assert itv["slot"] == "2026-12-22T14:00"
    assert itv["status"] == "SCHEDULED"
    assert "proposed_slot" not in itv
    assert svc.backend.outbox == []
