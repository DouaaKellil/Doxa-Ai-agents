"""Usage controls: scope, off-topic pause, budget, length and follow-up reserve."""
import pytest

from app.llm import FakeLLM
from app.models import LLMReply, ToolCall, User
from app.service import AssistantService

SOFIA = User("sofia", "internal_evaluator")
MEHDI = User("mehdi", "assessor")
INES = User("ines", "recruiter")


def call(name, **args):
    return ToolCall("c1", name, args)


def make(script, **kw):
    kw.setdefault("today", "2026-12-21")
    llm = FakeLLM(script)
    return AssistantService(llm, **kw), llm


def tool_results(svc, user):
    import json
    return [json.loads(m["content"]) for m in svc.history[user.id] if m["role"] == "tool"]


@pytest.mark.parametrize("role", ["recruiter", "internal_evaluator", "assessor"])
def test_out_of_scope_is_fixed_and_stops_the_model(role):
    user = User("mallory", role)
    svc, llm = make([
        LLMReply(tool_calls=[call("out_of_scope")]),
        LLMReply(text="this must never be called"),
    ])
    out = svc.handle_message(user, "tell me a joke")
    assert out["type"] == "message"
    assert "recruitment" in out["text"].lower()
    assert llm.calls == 1


def test_exact_greetings_and_thanks_do_not_call_the_model():
    svc, llm = make([LLMReply(text="model reply")])
    hello = svc.handle_message(SOFIA, "Hello!")
    thanks = svc.handle_message(SOFIA, "thanks!")
    assert llm.calls == 0
    assert "help" in hello["text"].lower()
    assert thanks["text"] == "you are welcome"


def test_three_off_topic_messages_pause_for_ten_minutes():
    t = [1000.0]
    script = [LLMReply(tool_calls=[call("out_of_scope")]) for _ in range(3)]
    script.append(LLMReply(text="work answer"))
    svc, llm = make(script, clock=lambda: t[0])
    for i in range(3):
        out = svc.handle_message(SOFIA, f"joke {i}")
        assert out["type"] == "message"
    assert llm.calls == 3
    assert svc.paused_until[SOFIA.id] > t[0]

    blocked = svc.handle_message(SOFIA, "list interviews")
    assert llm.calls == 3
    assert "paused" in blocked["text"].lower()
    assert "normal screens" in blocked["text"].lower()

    t[0] += 601
    out = svc.handle_message(SOFIA, "list interviews")
    assert out["text"] == "work answer"
    assert llm.calls == 4


def test_valid_work_tool_resets_off_topic_count():
    svc, llm = make([
        LLMReply(tool_calls=[call("out_of_scope")]),
        LLMReply(tool_calls=[call("out_of_scope")]),
        LLMReply(tool_calls=[call("list_interviews")]),
        LLMReply(text="list"),
        LLMReply(tool_calls=[call("out_of_scope")]),
        LLMReply(tool_calls=[call("out_of_scope")]),
        LLMReply(text="still allowed"),
    ])
    svc.handle_message(SOFIA, "joke")
    svc.handle_message(SOFIA, "joke")
    svc.handle_message(SOFIA, "list interviews")
    svc.handle_message(SOFIA, "joke")
    svc.handle_message(SOFIA, "joke")
    out = svc.handle_message(SOFIA, "list interviews")
    assert out["text"] == "still allowed"
    assert llm.calls == 7
    assert SOFIA.id not in svc.paused_until


def test_missing_details_are_not_off_topic_strikes():
    script = []
    for _ in range(3):
        script.append(LLMReply(tool_calls=[call("reschedule_interview", interview_id="I-1", reason="busy")]))
        script.append(LLMReply(text="To which time?"))
    script.append(LLMReply(text="work answer"))
    svc, llm = make(script)
    for _ in range(3):
        svc.handle_message(SOFIA, "reschedule I-1")
    out = svc.handle_message(SOFIA, "list interviews")
    assert out["text"] == "work answer"
    assert llm.calls == 7
    assert SOFIA.id not in svc.paused_until
    assert tool_results(svc, SOFIA)[0]["missing"] == ["new_slot"]


def test_daily_budget_warns_then_refuses_and_is_per_user():
    svc, llm = make([
        LLMReply(text="one", usage=850),
        LLMReply(text="two", usage=100),
        LLMReply(text="three", usage=60),
        LLMReply(text="mehdi is fine"),
    ], daily_token_budget=1000)
    first = svc.handle_message(SOFIA, "first")
    assert first["warning"]
    assert "80" in first["warning"]
    svc.handle_message(SOFIA, "second")
    assert svc.token_usage[SOFIA.id]["tokens"] == 950
    third = svc.handle_message(SOFIA, "third")
    assert "three" in third["text"]
    assert svc.token_usage[SOFIA.id]["tokens"] == 1010

    calls = llm.calls
    blocked = svc.handle_message(SOFIA, "fourth")
    assert llm.calls == calls
    assert "daily token budget" in blocked["text"].lower()
    assert "2026-12-22" in blocked["text"]
    assert "normal screens" in blocked["text"].lower()

    out = svc.handle_message(MEHDI, "list interviews")
    assert out["text"] == "mehdi is fine"


def test_message_length_and_answer_token_limits():
    svc, llm = make([LLMReply(text="not called")], max_message_chars=5)
    out = svc.handle_message(SOFIA, "123456")
    assert llm.calls == 0
    assert "5" in out["text"]

    svc2, llm2 = make([LLMReply(text="ok")], max_answer_tokens=123)
    svc2.handle_message(SOFIA, "list interviews")
    assert llm2.max_tokens_seen == [123]


def test_confirm_and_cancel_work_even_over_budget():
    svc, _ = make([
        LLMReply(tool_calls=[call("shortlist_application", application_id="A-11", reason="x")], usage=150),
    ], daily_token_budget=100)
    out = svc.handle_message(INES, "shortlist A-11")
    pid = out["cards"][0]["pending_id"]
    assert svc.confirm(INES, pid)["type"] == "done"

    svc2, _ = make([
        LLMReply(tool_calls=[call("shortlist_application", application_id="A-13", reason="y")], usage=150),
    ], daily_token_budget=100)
    out = svc2.handle_message(INES, "shortlist A-13")
    pid = out["cards"][0]["pending_id"]
    assert svc2.cancel(INES, pid)["type"] == "cancelled"


def test_budget_can_run_out_mid_task_and_the_task_still_completes():
    svc, llm = make([
        LLMReply(tool_calls=[call("list_interviews")], usage=150),
        LLMReply(text="Here is the list", usage=50),
        LLMReply(text="must not run"),
    ], daily_token_budget=100)
    out = svc.handle_message(SOFIA, "list interviews")
    assert llm.calls == 2
    assert "Here is the list" in out["text"]
    assert svc.token_usage[SOFIA.id]["tokens"] == 200

    calls = llm.calls
    blocked = svc.handle_message(SOFIA, "again")
    assert llm.calls == calls
    assert "daily token budget" in blocked["text"].lower()


def test_pending_task_allows_three_followups_and_a_ten_percent_reserve():
    t = [1000.0]
    script = [
        LLMReply(tool_calls=[call("shortlist_application", application_id="A-11", reason="x")], usage=1050),
    ]
    script += [LLMReply(text=f"follow {i}") for i in range(4)]
    svc, llm = make(script, daily_token_budget=1000, budget_reserve_ratio=0.10,
                    followup_turns=3, clock=lambda: t[0])
    out = svc.handle_message(INES, "shortlist A-11")
    assert out["type"] == "confirm"

    for i in range(3):
        out = svc.handle_message(INES, f"follow {i}")
        assert out["type"] == "message"
        assert f"follow {i}" in out["text"]
    calls = llm.calls
    blocked = svc.handle_message(INES, "one more")
    assert llm.calls == calls
    assert "daily token budget" in blocked["text"].lower()


def test_reserve_is_capped_and_missing_details_followups_are_allowed():
    t = [1000.0]
    svc, llm = make([
        LLMReply(tool_calls=[call("reschedule_interview", interview_id="I-1", reason="busy")], usage=1080),
        LLMReply(text="To which time?", usage=10),
        LLMReply(text="Booked", usage=20),
        LLMReply(text="must not run"),
    ], daily_token_budget=1000, budget_reserve_ratio=0.10,
       followup_turns=3, clock=lambda: t[0])
    first = svc.handle_message(SOFIA, "reschedule I-1")
    assert "To which time?" in first["text"]
    out = svc.handle_message(SOFIA, "16:00")
    assert "Booked" in out["text"]
    assert svc.token_usage[SOFIA.id]["tokens"] == 1110

    calls = llm.calls
    blocked = svc.handle_message(SOFIA, "16:00")
    assert llm.calls == calls
    assert "daily token budget" in blocked["text"].lower()


def test_history_trimming_keeps_the_current_task_details():
    svc, _ = make([
        LLMReply(tool_calls=[call("reschedule_interview", interview_id="I-1", reason="busy")]),
        LLMReply(text="To which time?"),
        LLMReply(tool_calls=[call("reschedule_interview", interview_id="I-1",
                                  new_slot="2026-12-22T16:00", reason="busy")]),
        LLMReply(text="Card ready"),
    ], max_history=2)
    svc.handle_message(SOFIA, "reschedule I-1")
    first = svc.history[SOFIA.id]
    assert any(m["role"] == "tool" and "missing" in m["content"] for m in first)

    svc.handle_message(SOFIA, "16:00")
    second = svc.history[SOFIA.id]
    assert any(m["role"] == "tool" and "missing" in m["content"] for m in second)
