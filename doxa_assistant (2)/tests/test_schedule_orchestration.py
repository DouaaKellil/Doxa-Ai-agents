"""Phase 3: schedule shortlisted candidates in one approval and give assessors questions."""
import json

import pytest

from app.llm import FakeLLM
from app.mock_backend import MockBackend
from app.models import LLMReply, ToolCall, User
from app.service import AssistantService

SOFIA = User("sofia", "internal_evaluator")
RECRUITER = User("ines", "recruiter")
MEHDI = User("mehdi", "assessor")
LINA = User("lina", "assessor")
NOW = "2026-12-21T12:00"


def call(name, **args):
    return ToolCall("c1", name, args)


def make(script):
    llm = FakeLLM(script)
    svc = AssistantService(llm, backend=MockBackend(now=NOW), today="2026-12-21")
    return svc, llm


def tool_results(svc, user):
    return [json.loads(m["content"]) for m in svc.history[user.id] if m["role"] == "tool"]


def schedule_direct(svc):
    plan = svc.backend.propose_shortlist_schedule()
    return svc.backend.apply_shortlist_schedule(plan)


@pytest.mark.parametrize("user", [RECRUITER, MEHDI])
def test_only_internal_evaluator_can_schedule_shortlisted_candidates(user):
    svc, _ = make([
        LLMReply(tool_calls=[call("schedule_shortlisted_candidates")]),
        LLMReply(text="Only the internal evaluator can schedule shortlisted candidates."),
    ])
    out = svc.handle_message(user, "Schedule the shortlisted candidates.")

    assert out["type"] == "message"
    assert tool_results(svc, user)[0]["error"] == "role"
    assert not svc.pending._items
    assert list(svc.backend.interviews) == ["I-1", "I-2", "I-3", "I-4"]
    assert svc.backend.outbox == []


def test_schedule_shortlisted_candidates_uses_one_approval_for_all():
    svc, _ = make([
        LLMReply(tool_calls=[call("schedule_shortlisted_candidates")]),
    ])
    out = svc.handle_message(SOFIA, "Schedule the shortlisted candidates.")

    assert out["type"] == "confirm"
    assert len(out["cards"]) == 1
    card = out["cards"][0]
    assert "A-14" in card["summary"]
    assert "A-15" in card["summary"]
    assert "A-11" not in card["summary"]
    assert "A-12" not in card["summary"]
    assert len(svc.pending._items) == 1
    assert "I-5" not in svc.backend.interviews
    assert "I-6" not in svc.backend.interviews
    assert svc.backend.outbox == []

    changes = card["details"]
    assert [c["application_id"] for c in changes] == ["A-14", "A-15"]
    assert changes[0]["assessor_id"] == "mehdi"
    assert changes[0]["slot"] == "2026-12-22T09:00"
    assert changes[0]["required_skills"] == ["architecture"]
    assert changes[1]["assessor_id"] == "lina"
    assert changes[1]["slot"] == "2026-12-22T09:00"
    assert changes[1]["required_skills"] == ["databases"]

    done = svc.confirm(SOFIA, card["pending_id"])
    assert done["type"] == "done"
    assert done["result"]["interviews"] == ["I-5", "I-6"]
    assert len(svc.backend.outbox) == 2
    assert svc.backend.applications["A-14"]["interview_id"] == "I-5"
    assert svc.backend.applications["A-15"]["interview_id"] == "I-6"

    first = svc.backend.interviews["I-5"]
    assert first["candidate"] == "C-15"
    assert first["job"] == "J-1"
    assert first["assessor"] == "mehdi"
    assert first["slot"] == "2026-12-22T09:00"
    assert first["proposed_slot"] == "2026-12-22T09:00"
    assert first["status"] == "PROPOSED"
    second = svc.backend.interviews["I-6"]
    assert second["candidate"] == "C-16"
    assert second["job"] == "J-2"
    assert second["assessor"] == "lina"
    assert second["slot"] == "2026-12-22T09:00"
    assert second["status"] == "PROPOSED"

    invite = svc.backend.outbox[0]
    assert invite["to"] == "C-15"
    assert invite["slot"] == "2026-12-22T09:00"
    assert invite["assessor_id"] == "mehdi"
    assert invite["type"] == "Technical interview"
    assert invite["place"]

    confirmed = svc.backend.confirm_proposed_slot("I-5", accepted=True)
    assert confirmed["status"] == "SCHEDULED"
    assert svc.backend.interviews["I-5"]["status"] == "SCHEDULED"


def test_schedule_questions_are_only_for_the_assigned_skills():
    svc, _ = make([])
    result = schedule_direct(svc)
    plans = {packet["assessor_id"]: packet for packet in result["questions"]}
    assert set(plans) == {"mehdi", "lina"}

    mehdi = plans["mehdi"]
    assert mehdi["interview_id"] == "I-5"
    assert mehdi["skills"] == ["architecture"]
    assert mehdi["questions"]
    assert {q["skill"] for q in mehdi["questions"]} == {"architecture"}

    lina = plans["lina"]
    assert lina["interview_id"] == "I-6"
    assert lina["skills"] == ["databases"]
    assert lina["questions"]
    assert {q["skill"] for q in lina["questions"]} == {"databases"}
    assert all("schema" in q["question"].lower() or "sql" in q["question"].lower()
               for q in lina["questions"])


def test_questions_are_unavailable_before_schedule_is_approved():
    svc, _ = make([
        LLMReply(tool_calls=[call("get_interview_questions", interview_id="I-1")]),
        LLMReply(text="Questions are available after the schedule is approved."),
    ])
    out = svc.handle_message(MEHDI, "What should I ask in I-1?")

    assert out["type"] == "message"
    result = tool_results(svc, MEHDI)[0]
    assert result["error"] == "precondition"
    assert "approved" in result["reason"].lower()


def test_assessors_can_read_only_their_own_interview_questions():
    svc, _ = make([])
    schedule_direct(svc)
    svc.llm.script = [
        LLMReply(tool_calls=[call("get_interview_questions", interview_id="I-5")]),
        LLMReply(tool_calls=[call("get_interview_questions", interview_id="I-6")]),
        LLMReply(text="I can only read my own interview questions."),
    ]
    svc.handle_message(MEHDI, "Give me the questions for I-5, then I-6.")
    own = tool_results(svc, MEHDI)[0]
    other = tool_results(svc, MEHDI)[1]
    assert own["data"]["assessor_id"] == "mehdi"
    assert {q["skill"] for q in own["data"]["questions"]} == {"architecture"}
    assert other["error"] == "precondition"
    assert "another assessor" in other["reason"].lower()

    svc.llm.script = [
        LLMReply(tool_calls=[call("get_interview_questions", interview_id="I-6")]),
        LLMReply(text="Here are Lina's questions."),
    ]
    svc.handle_message(LINA, "Give me my questions for I-6.")
    lina = tool_results(svc, LINA)[0]
    assert lina["data"]["assessor_id"] == "lina"
    assert {q["skill"] for q in lina["data"]["questions"]} == {"databases"}


def test_schedule_uses_another_qualified_assessor_when_first_is_unavailable():
    svc, _ = make([
        LLMReply(tool_calls=[call("schedule_shortlisted_candidates")]),
    ])
    svc.backend.unavailability["mehdi"] = [
        {"from": "2026-12-22T09:00", "until": "2026-12-22T10:00"}
    ]
    out = svc.handle_message(SOFIA, "Schedule the shortlisted candidates.")
    changes = out["cards"][0]["details"]

    assert changes[0]["application_id"] == "A-14"
    assert changes[0]["assessor_id"] == "lina"
    assert changes[0]["slot"] == "2026-12-22T09:00"
    assert changes[1]["application_id"] == "A-15"
    assert changes[1]["assessor_id"] == "lina"
    assert changes[1]["slot"] == "2026-12-22T10:00"
    assert (changes[0]["assessor_id"], changes[0]["slot"]) != (
        changes[1]["assessor_id"], changes[1]["slot"]
    )


def test_schedule_refuses_when_no_assessor_has_the_required_skill():
    svc, _ = make([
        LLMReply(tool_calls=[call("schedule_shortlisted_candidates")]),
        LLMReply(text="No qualified assessor is available for A-16."),
    ])
    svc.backend.jobs["J-3"] = {
        "title": "Security Specialist",
        "required_skills": ["security"],
        "interview_type": "Technical interview",
        "place": "Doxa HQ",
    }
    svc.backend.applications["A-16"] = {
        "candidate": "C-17", "job": "J-3", "status": "SHORTLISTED",
    }
    out = svc.handle_message(SOFIA, "Schedule the shortlisted candidates.")

    assert out["type"] == "message"
    result = tool_results(svc, SOFIA)[0]
    assert result["error"] == "no_qualified_assessor:A-16"
    assert not svc.pending._items
    assert "I-5" not in svc.backend.interviews
    assert svc.backend.outbox == []


def test_schedule_rechecks_application_state_at_confirmation():
    svc, _ = make([
        LLMReply(tool_calls=[call("schedule_shortlisted_candidates")]),
    ])
    out = svc.handle_message(SOFIA, "Schedule the shortlisted candidates.")
    pid = out["cards"][0]["pending_id"]
    svc.backend.applications["A-15"]["status"] = "REJECTED"

    result = svc.confirm(SOFIA, pid)
    assert result["type"] == "error"
    assert result["code"] == "state_changed:A-15"
    assert "I-5" not in svc.backend.interviews
    assert "I-6" not in svc.backend.interviews
    assert "interview_id" not in svc.backend.applications["A-14"]
    assert svc.backend.outbox == []
    assert svc.audit.events[-1]["event"] == "exec_error"


def test_schedule_rechecks_assessor_availability_at_confirmation():
    svc, _ = make([
        LLMReply(tool_calls=[call("schedule_shortlisted_candidates")]),
    ])
    out = svc.handle_message(SOFIA, "Schedule the shortlisted candidates.")
    pid = out["cards"][0]["pending_id"]
    svc.backend.interviews["I-9"] = {
        "candidate": "C-99", "assessor": "mehdi",
        "slot": "2026-12-22T09:00", "status": "SCHEDULED",
    }

    result = svc.confirm(SOFIA, pid)
    assert result["type"] == "error"
    assert result["code"] == "evaluator_unavailable:A-14"
    assert "I-5" not in svc.backend.interviews
    assert "I-6" not in svc.backend.interviews
    assert "interview_id" not in svc.backend.applications["A-15"]
    assert svc.backend.outbox == []
    assert svc.backend.interview_questions == {}


def test_scheduled_batch_confirmation_is_single_use():
    svc, _ = make([
        LLMReply(tool_calls=[call("schedule_shortlisted_candidates")]),
    ])
    out = svc.handle_message(SOFIA, "Schedule the shortlisted candidates.")
    pid = out["cards"][0]["pending_id"]
    assert svc.confirm(SOFIA, pid)["type"] == "done"

    again = svc.confirm(SOFIA, pid)
    assert again["type"] == "error"
    assert again["code"] == "already_used"
    assert len(svc.backend.interviews) == 6
    assert len(svc.backend.outbox) == 2


def test_schedule_requires_some_shortlisted_candidate_waiting():
    svc, _ = make([
        LLMReply(tool_calls=[call("schedule_shortlisted_candidates")]),
        LLMReply(text="There are no shortlisted candidates waiting."),
    ])
    for app in svc.backend.applications.values():
        if app["status"] == "SHORTLISTED":
            app["status"] = "SCHEDULED"
    out = svc.handle_message(SOFIA, "Schedule the shortlisted candidates.")

    assert out["type"] == "message"
    assert tool_results(svc, SOFIA)[0]["error"] == "precondition"
    assert not svc.pending._items
