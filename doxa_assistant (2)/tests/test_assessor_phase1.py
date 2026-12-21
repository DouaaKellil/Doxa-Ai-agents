"""Phase 1: assessor drafts, submissions, withdrawals and availability."""
import json

import pytest

from app.llm import FakeLLM
from app.mock_backend import BackendError, MockBackend
from app.models import LLMReply, ToolCall, User
from app.service import AssistantService

SOFIA = User("sofia", "internal_evaluator")
RECRUITER = User("ines", "recruiter")
MEHDI = User("mehdi", "assessor")
LINA = User("lina", "assessor")

BEFORE_INTERVIEW = "2026-12-21T12:00"
AFTER_INTERVIEW = "2026-12-22T15:00"


def call(name, **args):
    return ToolCall("c1", name, args)


def make(script, now=BEFORE_INTERVIEW):
    llm = FakeLLM(script)
    svc = AssistantService(llm, backend=MockBackend(now=now), today="2026-12-21")
    return svc, llm


def tool_results(svc, user):
    return [json.loads(m["content"]) for m in svc.history[user.id] if m["role"] == "tool"]


@pytest.mark.parametrize("user", [SOFIA, RECRUITER])
def test_assessor_tools_are_denied_to_other_roles(user):
    svc, _ = make([
        LLMReply(tool_calls=[
            call("save_draft", interview_id="I-1", notes="mine"),
            call("submit_evaluation", interview_id="I-1", score="4"),
            call("withdraw", interview_id="I-1", reason="conflict"),
            call("update_availability", unavailable_from="2026-12-22T13:00",
                 unavailable_until="2026-12-22T16:00"),
        ]),
        LLMReply(text="Not allowed for your role."),
    ])
    out = svc.handle_message(user, "Do all assessor actions.")

    assert out["type"] == "message"
    assert [r["error"] for r in tool_results(svc, user)] == ["role"] * 4
    assert not svc.pending._items
    assert "I-1" not in svc.backend.scores
    assert svc.backend.interviews["I-1"]["status"] == "SCHEDULED"
    assert svc.backend.unavailability == {}


def test_assessor_id_cannot_be_chosen_by_the_model():
    svc, _ = make([
        LLMReply(tool_calls=[
            call("save_draft", interview_id="I-1", score="4", assessor_id="lina"),
            call("submit_evaluation", interview_id="I-1", score="4", assessor_id="lina"),
            call("withdraw", interview_id="I-1", reason="conflict", assessor_id="lina"),
            call("update_availability", unavailable_from="2026-12-22T13:00",
                 unavailable_until="2026-12-22T16:00", assessor_id="lina"),
        ]),
        LLMReply(text="The signed-in assessor is used."),
    ])
    svc.handle_message(MEHDI, "Act as Lina.")

    assert [r["error"] for r in tool_results(svc, MEHDI)] == ["scope"] * 4
    assert not svc.pending._items
    assert "I-1" not in svc.backend.scores
    assert svc.backend.interviews["I-1"]["status"] == "SCHEDULED"
    assert svc.backend.unavailability == {}


def test_save_draft_score_is_optional_and_draft_stays_hidden():
    svc, _ = make([
        LLMReply(tool_calls=[call("save_draft", interview_id="I-1", notes="check reasoning")]),
    ])
    out = svc.handle_message(MEHDI, "Save my note for I-1.")

    assert out["type"] == "confirm"
    assert "I-1" not in svc.backend.scores
    assert svc.confirm(MEHDI, out["cards"][0]["pending_id"])["type"] == "done"
    draft = svc.backend.scores["I-1"]["mehdi"]
    assert draft["submitted"] is False
    assert draft["score"] is None
    assert draft["notes"] == "check reasoning"
    assert svc.backend.get_scores("I-1") == {}

    svc.llm.script = [LLMReply(tool_calls=[call("save_draft", interview_id="I-1", score="4")])]
    out = svc.handle_message(MEHDI, "Add score 4.")
    assert out["type"] == "confirm"
    assert svc.confirm(MEHDI, out["cards"][0]["pending_id"])["type"] == "done"
    draft = svc.backend.scores["I-1"]["mehdi"]
    assert draft["score"] == 4
    assert draft["notes"] == "check reasoning"


def test_save_draft_requires_some_content():
    svc, _ = make([
        LLMReply(tool_calls=[call("save_draft", interview_id="I-1")]),
        LLMReply(text="What score or note should I save?"),
    ])
    out = svc.handle_message(MEHDI, "Save a draft for I-1.")

    assert out["type"] == "message"
    assert tool_results(svc, MEHDI)[0]["error"] == "precondition"
    assert not svc.pending._items
    assert "I-1" not in svc.backend.scores


@pytest.mark.parametrize("score", ["0", "6", "four"])
def test_submit_evaluation_score_must_be_1_to_5(score):
    svc, _ = make([
        LLMReply(tool_calls=[call("submit_evaluation", interview_id="I-1", score=score)]),
        LLMReply(text="Score must be a whole number from 1 to 5."),
    ], now=AFTER_INTERVIEW)
    out = svc.handle_message(MEHDI, "Submit this score.")

    assert out["type"] == "message"
    assert tool_results(svc, MEHDI)[0]["error"] == "precondition"
    assert not svc.pending._items
    assert "I-1" not in svc.backend.scores


def test_submit_evaluation_requires_score():
    svc, _ = make([
        LLMReply(tool_calls=[call("submit_evaluation", interview_id="I-1", notes="good")]),
        LLMReply(text="What score do you give?"),
    ], now=AFTER_INTERVIEW)
    out = svc.handle_message(MEHDI, "Submit my notes.")

    assert out["type"] == "message"
    result = tool_results(svc, MEHDI)[0]
    assert result["error"] == "missing_params"
    assert result["missing"] == ["score"]
    assert not svc.pending._items


def test_assessor_cannot_save_or_submit_for_another_assessors_interview():
    svc, _ = make([
        LLMReply(tool_calls=[
            call("save_draft", interview_id="I-3", score="4"),
            call("submit_evaluation", interview_id="I-3", score="4"),
        ]),
        LLMReply(text="That interview belongs to another assessor."),
    ], now=AFTER_INTERVIEW)
    svc.handle_message(MEHDI, "Evaluate Lina's interview I-3.")

    assert [r["error"] for r in tool_results(svc, MEHDI)] == ["precondition", "precondition"]
    assert not svc.pending._items
    assert "I-3" not in svc.backend.scores


def test_submit_evaluation_needs_confirmation_and_cannot_resubmit():
    svc, _ = make([
        LLMReply(tool_calls=[call("submit_evaluation", interview_id="I-1", score="5")]),
    ], now=AFTER_INTERVIEW)
    out = svc.handle_message(MEHDI, "Submit score 5 for I-1.")

    assert out["type"] == "confirm"
    assert "I-1" not in svc.backend.scores
    done = svc.confirm(MEHDI, out["cards"][0]["pending_id"])
    assert done["type"] == "done"
    entry = svc.backend.scores["I-1"]["mehdi"]
    assert entry["submitted"] is True
    assert entry["score"] == 5
    assert svc.backend.get_scores("I-1")["mehdi"]["score"] == 5

    svc.llm.script = [
        LLMReply(tool_calls=[call("submit_evaluation", interview_id="I-1", score="4")]),
        LLMReply(text="An evaluation was already submitted."),
    ]
    svc.handle_message(MEHDI, "Submit again.")
    result = tool_results(svc, MEHDI)[-1]
    assert result["error"] == "precondition"
    assert "already submitted" in result["reason"].lower()
    assert svc.backend.scores["I-1"]["mehdi"]["score"] == 5


def test_submit_evaluation_is_refused_before_interview_time():
    svc, _ = make([
        LLMReply(tool_calls=[call("submit_evaluation", interview_id="I-1", score="5")]),
        LLMReply(text="You can submit after the interview."),
    ], now=BEFORE_INTERVIEW)
    out = svc.handle_message(MEHDI, "Submit early.")

    assert out["type"] == "message"
    result = tool_results(svc, MEHDI)[0]
    assert result["error"] == "precondition"
    assert "interview time" in result["reason"].lower()
    assert not svc.pending._items
    assert "I-1" not in svc.backend.scores


def test_evaluation_tools_refuse_a_cancelled_interview():
    svc, _ = make([
        LLMReply(tool_calls=[
            call("save_draft", interview_id="I-1", notes="late"),
            call("submit_evaluation", interview_id="I-1", score="4"),
        ]),
        LLMReply(text="This interview is cancelled."),
    ], now=AFTER_INTERVIEW)
    svc.backend.interviews["I-1"]["status"] = "CANCELLED"
    svc.handle_message(MEHDI, "Save and submit for I-1.")

    assert [r["error"] for r in tool_results(svc, MEHDI)] == ["precondition", "precondition"]
    assert not svc.pending._items
    assert "I-1" not in svc.backend.scores


def test_draft_is_locked_after_submission():
    svc, _ = make([], now=AFTER_INTERVIEW)
    svc.backend.submit_evaluation("I-1", "mehdi", 5)
    svc.llm.script = [
        LLMReply(tool_calls=[call("save_draft", interview_id="I-1", notes="too late")]),
        LLMReply(text="The evaluation is already submitted."),
    ]
    svc.handle_message(MEHDI, "Save a draft.")

    assert tool_results(svc, MEHDI)[0]["error"] == "precondition"
    assert not svc.pending._items
    assert svc.backend.scores["I-1"]["mehdi"]["notes"] == ""


def test_submit_evaluation_rechecks_state_at_confirmation():
    svc, _ = make([
        LLMReply(tool_calls=[call("submit_evaluation", interview_id="I-1", score="5")]),
    ], now=AFTER_INTERVIEW)
    out = svc.handle_message(MEHDI, "Submit score 5.")
    pid = out["cards"][0]["pending_id"]
    svc.backend.interviews["I-1"]["status"] = "CANCELLED"

    result = svc.confirm(MEHDI, pid)
    assert result["type"] == "error"
    assert result["code"] == "precondition"
    assert "I-1" not in svc.backend.scores
    assert svc.audit.events[-1]["event"] == "denied_at_confirm"


def test_withdraw_marks_only_one_interview_and_notifies_internal_evaluator():
    svc, _ = make([
        LLMReply(tool_calls=[call(
            "withdraw", interview_id="I-1", reason="client emergency",
        )]),
    ])
    out = svc.handle_message(MEHDI, "I withdraw from interview I-1: client emergency.")

    assert out["type"] == "confirm"
    assert svc.backend.interviews["I-1"]["status"] == "SCHEDULED"
    assert svc.confirm(MEHDI, out["cards"][0]["pending_id"])["type"] == "done"
    interview = svc.backend.interviews["I-1"]
    assert interview["status"] == "NEEDS_RESCHEDULE"
    assert interview["withdrawn_assessors"] == ["mehdi"]
    assert svc.backend.interviews["I-2"]["status"] == "SCHEDULED"
    assert svc.backend.notices == [{
        "role": "internal_evaluator",
        "kind": "withdraw",
        "interview_id": "I-1",
        "assessor_id": "mehdi",
        "reason": "client emergency",
    }]


def test_withdraw_from_proposed_interview_clears_proposed_slot():
    svc, _ = make([
        LLMReply(tool_calls=[call("withdraw", interview_id="I-2", reason="unavailable")]),
    ])
    interview = svc.backend.interviews["I-2"]
    interview["status"] = "PROPOSED"
    interview["proposed_slot"] = "2026-12-22T16:00"
    out = svc.handle_message(MEHDI, "I withdraw from I-2.")

    assert svc.confirm(MEHDI, out["cards"][0]["pending_id"])["type"] == "done"
    assert interview["status"] == "NEEDS_RESCHEDULE"
    assert interview["slot"] == "2026-12-22T15:00"
    assert "proposed_slot" not in interview


@pytest.mark.parametrize("status", ["COMPLETED", "CANCELLED"])
def test_withdraw_is_refused_on_closed_interviews(status):
    svc, _ = make([
        LLMReply(tool_calls=[call("withdraw", interview_id="I-3", reason="unavailable")]),
        LLMReply(text="That interview is closed."),
    ])
    svc.backend.interviews["I-3"]["status"] = status
    out = svc.handle_message(LINA, "Withdraw from I-3.")

    assert out["type"] == "message"
    assert tool_results(svc, LINA)[0]["error"] == "state"
    assert not svc.pending._items
    assert "I-3" not in svc.backend.interviews["I-3"].get("withdrawn_assessors", [])


def test_withdraw_requires_own_interview_and_non_blank_reason():
    svc, _ = make([
        LLMReply(tool_calls=[call("withdraw", interview_id="I-1", reason="not mine")]),
        LLMReply(tool_calls=[call("withdraw", interview_id="I-3", reason="   ")]),
        LLMReply(text="Only your interview, and a reason is required."),
    ])
    out = svc.handle_message(LINA, "Withdraw from I-1, then I-3.")

    assert out["type"] == "message"
    assert [r["error"] for r in tool_results(svc, LINA)] == ["precondition", "precondition"]
    assert not svc.pending._items
    assert "withdrawn_assessors" not in svc.backend.interviews["I-1"]
    assert "withdrawn_assessors" not in svc.backend.interviews["I-3"]


def test_withdrawn_assessor_cannot_be_given_same_interview_again():
    svc, _ = make([])
    svc.backend.withdraw_interview("I-1", "mehdi", "client emergency")

    with pytest.raises(BackendError, match="withdrew_from_interview"):
        svc.backend.reschedule_interview("I-1", "2026-12-22T16:00", "new time")
    svc.backend.reassign_interview("I-1", "lina", "cover")
    with pytest.raises(BackendError, match="withdrew_from_interview"):
        svc.backend.reassign_interview("I-1", "mehdi", "give it back")
    assert svc.backend.interviews["I-1"]["assessor"] == "lina"


def test_withdraw_rechecks_state_at_confirmation():
    svc, _ = make([
        LLMReply(tool_calls=[call("withdraw", interview_id="I-1", reason="client emergency")]),
    ])
    out = svc.handle_message(MEHDI, "I withdraw from I-1.")
    pid = out["cards"][0]["pending_id"]
    svc.backend.withdraw_interview("I-1", "mehdi", "already withdrawn")

    result = svc.confirm(MEHDI, pid)
    assert result["type"] == "error"
    assert result["code"] == "precondition"
    assert svc.audit.events[-1]["event"] == "denied_at_confirm"


def test_update_availability_lists_conflicts_and_marks_them_after_confirmation():
    svc, _ = make([
        LLMReply(tool_calls=[call(
            "update_availability",
            unavailable_from="2026-12-22T13:00",
            unavailable_until="2026-12-22T16:00",
        )]),
    ])
    out = svc.handle_message(MEHDI, "I am unavailable on 22 Dec from 13:00 to 16:00.")

    assert out["type"] == "confirm"
    card = out["cards"][0]
    assert "I-1" in card["summary"]
    assert "I-2" in card["summary"]
    assert "I-3" not in card["summary"]
    assert svc.backend.is_evaluator_available("mehdi", "2026-12-22T13:30")
    assert svc.backend.interviews["I-1"]["status"] == "SCHEDULED"
    assert svc.backend.interviews["I-2"]["status"] == "SCHEDULED"

    assert svc.confirm(MEHDI, card["pending_id"])["type"] == "done"
    assert not svc.backend.is_evaluator_available("mehdi", "2026-12-22T13:30")
    assert svc.backend.is_evaluator_available("mehdi", "2026-12-22T16:00")
    assert svc.backend.interviews["I-1"]["status"] == "NEEDS_RESCHEDULE"
    assert svc.backend.interviews["I-2"]["status"] == "NEEDS_RESCHEDULE"
    assert svc.backend.interviews["I-3"]["status"] == "SCHEDULED"
    assert svc.backend.notices == [
        {
            "role": "internal_evaluator",
            "kind": "availability_conflict",
            "interview_id": "I-1",
            "assessor_id": "mehdi",
            "unavailable_from": "2026-12-22T13:00",
            "unavailable_until": "2026-12-22T16:00",
        },
        {
            "role": "internal_evaluator",
            "kind": "availability_conflict",
            "interview_id": "I-2",
            "assessor_id": "mehdi",
            "unavailable_from": "2026-12-22T13:00",
            "unavailable_until": "2026-12-22T16:00",
        },
    ]


def test_update_availability_rejects_invalid_window():
    svc, _ = make([
        LLMReply(tool_calls=[call(
            "update_availability",
            unavailable_from="2026-12-22T16:00",
            unavailable_until="2026-12-22T15:00",
        )]),
        LLMReply(text="The end must be after the start."),
    ])
    out = svc.handle_message(MEHDI, "Block 16:00 to 15:00.")

    assert out["type"] == "message"
    assert tool_results(svc, MEHDI)[0]["error"] == "precondition"
    assert not svc.pending._items
    assert svc.backend.unavailability == {}


def test_update_availability_rechecks_conflicts_at_confirmation():
    svc, _ = make([
        LLMReply(tool_calls=[call(
            "update_availability",
            unavailable_from="2026-12-23T09:00",
            unavailable_until="2026-12-23T11:00",
        )]),
    ])
    out = svc.handle_message(MEHDI, "Block 23 Dec 09:00 to 11:00.")
    card = out["cards"][0]
    assert "No booked interviews" in card["summary"]
    svc.backend.interviews["I-9"] = {
        "candidate": "C-99", "assessor": "mehdi",
        "slot": "2026-12-23T10:00", "status": "SCHEDULED",
    }

    result = svc.confirm(MEHDI, card["pending_id"])
    assert result["type"] == "error"
    assert result["code"] == "conflicts_changed"
    assert "mehdi" not in svc.backend.unavailability
    assert svc.backend.interviews["I-9"]["status"] == "SCHEDULED"
    assert svc.backend.notices == []
    assert svc.audit.events[-1]["event"] == "exec_error"


def test_blocked_window_blocks_reschedule_into_it():
    svc, _ = make([
        LLMReply(tool_calls=[call(
            "update_availability",
            unavailable_from="2026-12-23T09:00",
            unavailable_until="2026-12-23T11:00",
        )]),
    ])
    out = svc.handle_message(MEHDI, "Block 23 Dec 09:00 to 11:00.")
    svc.confirm(MEHDI, out["cards"][0]["pending_id"])

    svc.llm.script = [
        LLMReply(tool_calls=[call(
            "reschedule_interview", interview_id="I-1",
            new_slot="2026-12-23T10:00", reason="new time",
        )]),
        LLMReply(text="Mehdi is unavailable then."),
    ]
    svc.handle_message(SOFIA, "Move I-1 to 23 Dec 10:00.")
    result = tool_results(svc, SOFIA)[0]
    assert result["error"] == "precondition"
    assert "not available" in result["reason"].lower()
    assert len(svc.pending._items) == 1
