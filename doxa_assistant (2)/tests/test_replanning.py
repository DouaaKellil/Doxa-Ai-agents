"""Gap: replanning an absent evaluator's interviews."""
import json

from app.llm import FakeLLM
from app.models import LLMReply, ToolCall, User
from app.service import AssistantService

SOFIA = User("sofia", "internal_evaluator")


def call(name, **args):
    return ToolCall("c1", name, args)


def make(script):
    llm = FakeLLM(script)
    return AssistantService(llm, today="2026-12-21"), llm


def tool_results(svc, user):
    return [json.loads(m["content"]) for m in svc.history[user.id] if m["role"] == "tool"]


def test_replan_only_affects_interviews_inside_window_and_prefers_same_time():
    svc, _ = make([LLMReply(tool_calls=[call(
        "replan_evaluator_interviews",
        evaluator_id="mehdi",
        unavailable_from="2026-12-22T14:00",
        unavailable_until="2026-12-22T15:00",
        reason="absent for one hour",
    )])])
    out = svc.handle_message(SOFIA, "Mehdi is absent on 22 December from 14:00 to 15:00.")
    assert out["type"] == "confirm"
    card = out["cards"][0]
    assert "I-1" in card["summary"]
    assert "I-2" not in card["summary"]              # outside the window
    assert len(card["details"]) == 1
    change = card["details"][0]
    assert change["interview_id"] == "I-1"
    assert change["action"] == "reassign"            # another qualified evaluator at the same time
    assert change["to_assessor"] == "lina"
    assert change["old_slot"] == "2026-12-22T14:00"
    assert svc.backend.interviews["I-1"]["assessor"] == "mehdi"   # nothing applied yet

    done = svc.confirm(SOFIA, card["pending_id"])
    assert done["type"] == "done"
    assert svc.backend.interviews["I-1"]["assessor"] == "lina"
    assert svc.backend.interviews["I-1"]["slot"] == "2026-12-22T14:00"
    assert svc.backend.interviews["I-2"]["assessor"] == "mehdi"
    assert svc.backend.outbox == []                  # no time change, no email


def test_new_time_is_proposed_and_only_used_if_no_evaluator_is_available():
    svc, _ = make([LLMReply(tool_calls=[call(
        "replan_evaluator_interviews",
        evaluator_id="mehdi",
        unavailable_from="2026-12-22T14:00",
        unavailable_until="2026-12-22T15:00",
        reason="absent for one hour",
    )])])
    # Lina, the only other qualified evaluator, is busy at the same time.
    svc.backend.interviews["I-9"] = {
        "candidate": "C-99", "assessor": "lina",
        "slot": "2026-12-22T14:00", "status": "SCHEDULED",
    }
    out = svc.handle_message(SOFIA, "Mehdi is absent on 22 December from 14:00 to 15:00.")
    change = out["cards"][0]["details"][0]
    assert change["action"] == "reschedule"
    assert change["assessor"] == "mehdi"
    assert change["new_slot"] == "2026-12-22T16:00"  # after window, skipping Mehdi's 15:00 interview
    assert "confirm" in out["cards"][0]["summary"].lower()

    assert svc.confirm(SOFIA, out["cards"][0]["pending_id"])["type"] == "done"
    itv = svc.backend.interviews["I-1"]
    assert itv["slot"] == "2026-12-22T14:00"          # old time kept until candidate confirms
    assert itv["proposed_slot"] == "2026-12-22T16:00"
    assert itv["status"] == "PROPOSED"
    assert len(svc.backend.outbox) == 1              # email sent after changes succeeded
    assert svc.backend.outbox[0]["to"] == "C-11"

    confirmed = svc.backend.confirm_proposed_slot("I-1", accepted=True)
    assert confirmed["slot"] == "2026-12-22T16:00"
    assert itv["status"] == "SCHEDULED"
    assert "proposed_slot" not in itv


def test_withdrawn_evaluator_replans_all_upcoming_interviews():
    svc, _ = make([LLMReply(tool_calls=[call(
        "replan_evaluator_interviews",
        evaluator_id="mehdi",
        withdrawn="true",
        reason="withdrew from the process",
    )])])
    out = svc.handle_message(SOFIA, "Mehdi withdrew completely.")
    assert out["type"] == "confirm"
    assert [c["interview_id"] for c in out["cards"][0]["details"]] == ["I-1", "I-2"]
    assert all(c["action"] == "reassign" for c in out["cards"][0]["details"])
    assert svc.confirm(SOFIA, out["cards"][0]["pending_id"])["type"] == "done"
    assert svc.backend.interviews["I-1"]["assessor"] == "lina"
    assert svc.backend.interviews["I-2"]["assessor"] == "lina"
    assert svc.backend.interviews["I-4"]["assessor"] == "lina"   # completed, untouched
    assert svc.backend.outbox == []


def test_unclear_window_asks_for_dates_and_creates_nothing():
    svc, _ = make([
        LLMReply(tool_calls=[call(
            "replan_evaluator_interviews",
            evaluator_id="mehdi",
            reason="absent",
        )]),
        LLMReply(text="When is Mehdi unavailable? Please give the start and end date and time."),
    ])
    out = svc.handle_message(SOFIA, "Mehdi will be absent, replan his interviews.")
    assert out["type"] == "message"
    result = tool_results(svc, SOFIA)[0]
    assert result["error"] == "missing_params"
    assert set(result["missing"]) == {"unavailable_from", "unavailable_until"}
    assert not svc.pending._items
    assert svc.backend.interviews["I-1"]["assessor"] == "mehdi"
    assert ("denied", "missing") in [(e["event"], e["outcome"]) for e in svc.audit.events]
