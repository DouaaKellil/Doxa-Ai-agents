"""Usage controls: scope, off-topic pause, budget, length and follow-up reserve."""
import json
from datetime import datetime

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
    kw.setdefault("usage_path", None)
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


def test_rate_limit_blocks_after_ten_new_requests_and_says_reset():
    t = [1000.0]
    script = [LLMReply(text=f"reply {i}") for i in range(11)]
    svc, llm = make(script, clock=lambda: t[0])
    for i in range(10):
        out = svc.handle_message(SOFIA, f"work {i}")
        assert out["text"] == f"reply {i}"

    blocked = svc.handle_message(SOFIA, "work 11")
    assert llm.calls == 10
    assert "10 new requests per minute" in blocked["text"]
    assert "resets in 60 seconds" in blocked["text"]
    assert "normal screens" in blocked["text"].lower()

    t[0] += 61
    out = svc.handle_message(SOFIA, "work 12")
    assert out["text"] == "reply 10"
    assert llm.calls == 11


def test_rate_limit_is_configurable_and_per_user():
    t = [1000.0]
    svc, llm = make(
        [LLMReply(text="one"), LLMReply(text="two"), LLMReply(text="other")],
        max_requests_per_minute=2,
        clock=lambda: t[0],
    )
    assert svc.handle_message(SOFIA, "a")["text"] == "one"
    assert svc.handle_message(SOFIA, "b")["text"] == "two"
    blocked = svc.handle_message(SOFIA, "c")
    assert "2 new requests per minute" in blocked["text"]
    assert svc.handle_message(MEHDI, "d")["text"] == "other"
    assert llm.calls == 3


def test_rate_limit_does_not_cut_running_task():
    svc, llm = make([
        LLMReply(tool_calls=[call("list_interviews")], usage=1),
        LLMReply(text="done", usage=1),
        LLMReply(text="must not run"),
    ], max_requests_per_minute=1)
    out = svc.handle_message(SOFIA, "list interviews")
    assert out["text"] == "done"
    assert llm.calls == 2

    blocked = svc.handle_message(SOFIA, "again")
    assert llm.calls == 2
    assert "new requests per minute" in blocked["text"]


def test_in_progress_followups_bypass_rate_limit():
    svc, llm = make([
        LLMReply(tool_calls=[call("reschedule_interview", interview_id="I-1", reason="busy")]),
        LLMReply(text="To which time?"),
        LLMReply(tool_calls=[call("reschedule_interview", interview_id="I-1",
                                  new_slot="2026-12-22T16:00", reason="busy")]),
    ], max_requests_per_minute=1)
    first = svc.handle_message(SOFIA, "reschedule I-1")
    assert "To which time?" in first["text"]

    second = svc.handle_message(SOFIA, "16:00")
    assert second["type"] == "confirm"
    assert svc.confirm(SOFIA, second["cards"][0]["pending_id"])["type"] == "done"


def test_global_daily_limit_defaults_to_one_million_and_is_shared():
    default_svc, _ = make([])
    assert default_svc.global_daily_token_limit == 1_000_000

    svc, llm = make([
        LLMReply(text="sofia ok", usage=150),
        LLMReply(text="mehdi ok", usage=60),
        LLMReply(text="must not run"),
    ], global_daily_token_limit=200)
    assert svc.handle_message(SOFIA, "a")["text"] == "sofia ok"
    assert svc.handle_message(MEHDI, "b")["text"] == "mehdi ok"

    blocked = svc.handle_message(INES, "c")
    assert llm.calls == 2
    assert "global daily token limit" in blocked["text"].lower()
    assert "2026-12-22" in blocked["text"]
    assert "normal screens" in blocked["text"].lower()


def test_global_limit_does_not_cut_running_task_and_confirm_cancel_work():
    svc, llm = make([
        LLMReply(tool_calls=[call("list_interviews")], usage=150),
        LLMReply(text="Here is the list", usage=50),
        LLMReply(text="must not run"),
    ], global_daily_token_limit=100)
    out = svc.handle_message(SOFIA, "list interviews")
    assert llm.calls == 2
    assert "Here is the list" in out["text"]
    assert sum(e["tokens"] for e in svc.token_usage.values()) == 200

    blocked = svc.handle_message(SOFIA, "again")
    assert llm.calls == 2
    assert "global daily token limit" in blocked["text"].lower()

    svc2, _ = make([
        LLMReply(tool_calls=[call("shortlist_application", application_id="A-11", reason="x")], usage=150),
    ], global_daily_token_limit=100, max_requests_per_minute=1)
    out = svc2.handle_message(INES, "shortlist A-11")
    assert svc2.confirm(INES, out["cards"][0]["pending_id"])["type"] == "done"

    svc3, _ = make([
        LLMReply(tool_calls=[call("shortlist_application", application_id="A-13", reason="y")], usage=150),
    ], global_daily_token_limit=100, max_requests_per_minute=1)
    out = svc3.handle_message(INES, "shortlist A-13")
    assert svc3.cancel(INES, out["cards"][0]["pending_id"])["type"] == "cancelled"


def test_daily_limits_reset_after_midnight_on_same_service():
    t = [datetime(2026, 12, 21, 23, 59).timestamp()]
    svc, llm = make([
        LLMReply(text="before", usage=150),
        LLMReply(text="sofia after", usage=10),
        LLMReply(text="mehdi after", usage=20),
    ], daily_token_budget=100, global_daily_token_limit=100,
        clock=lambda: t[0], today=None)
    assert "before" in svc.handle_message(SOFIA, "before")["text"]

    blocked_global = svc.handle_message(MEHDI, "blocked")
    assert "global daily token limit" in blocked_global["text"].lower()
    blocked_user = svc.handle_message(SOFIA, "blocked")
    assert "daily token budget" in blocked_user["text"].lower()

    t[0] = datetime(2026, 12, 22, 0, 1).timestamp()
    assert svc.handle_message(SOFIA, "after")["text"] == "sofia after"
    assert svc.handle_message(MEHDI, "after")["text"] == "mehdi after"
    assert llm.calls == 3
    assert svc.token_usage[SOFIA.id]["day"] == "2026-12-22"
    assert svc._global_usage() == 30


def test_daily_usage_persists_user_date_tokens_only_and_reloads(tmp_path):
    path = tmp_path / "usage.jsonl"
    svc, _ = make([LLMReply(text="ok", usage=120)], today="2026-12-21", usage_path=path)
    svc.handle_message(SOFIA, "work")
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert lines == [{"user": "sofia", "date": "2026-12-21", "tokens": 120}]
    assert set(lines[0]) == {"user", "date", "tokens"}

    svc2, llm2 = make(
        [LLMReply(text="must not run")],
        today="2026-12-21",
        usage_path=path,
        daily_token_budget=100,
    )
    blocked = svc2.handle_message(SOFIA, "next")
    assert llm2.calls == 0
    assert svc2.token_usage[SOFIA.id]["tokens"] == 120
    assert "daily token budget" in blocked["text"].lower()

    svc3, llm3 = make(
        [LLMReply(text="must not run")],
        today="2026-12-21",
        usage_path=path,
        global_daily_token_limit=100,
    )
    blocked_global = svc3.handle_message(MEHDI, "next")
    assert llm3.calls == 0
    assert "global daily token limit" in blocked_global["text"].lower()

    svc4, _ = make(
        [LLMReply(text="new day", usage=10)],
        today="2026-12-22",
        usage_path=path,
        daily_token_budget=100,
    )
    assert svc4.handle_message(SOFIA, "next day")["text"] == "new day"
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert records == [
        {"user": "sofia", "date": "2026-12-21", "tokens": 120},
        {"user": "sofia", "date": "2026-12-22", "tokens": 10},
    ]


# ------------------------------------------------------- Fix 1: pause guards

class FlakyLLM:
    """Raises on the first `fail_first` calls, then recovers. For model-error tests."""

    def __init__(self, fail_first=1):
        self.fail_first = fail_first
        self.calls = 0

    def chat(self, system, messages, tools, max_tokens=None, tool_choice=None):
        self.calls += 1
        if self.calls <= self.fail_first:
            raise RuntimeError("model unavailable")
        return LLMReply(text="recovered")


def test_followup_is_blocked_during_a_pause():
    svc, llm = make([LLMReply(text="must not run")])
    svc.task_turns[SOFIA.id] = 3                     # reserved follow-up turns...
    svc.paused_until[SOFIA.id] = svc.clock() + 600   # ...but the user is paused
    out = svc.handle_message(SOFIA, "tell me more")
    assert llm.calls == 0                           # pause blocks before the model
    assert "paused" in out["text"].lower()
    assert svc.task_turns[SOFIA.id] == 3             # pause must not eat follow-up turns


def test_model_error_says_failed_and_retry_is_clean():
    llm = FlakyLLM(fail_first=1)
    svc = AssistantService(llm, today="2026-12-21", usage_path=None)
    out = svc.handle_message(SOFIA, "list interviews")
    assert out["type"] == "error"
    assert "try again" in out["text"].lower()        # I1: say it failed
    # the failed turn left no dangling user message behind
    assert not [m for m in svc.history.get(SOFIA.id, []) if m["role"] == "user"]
    # a retry works and the message is recorded exactly once
    out2 = svc.handle_message(SOFIA, "list interviews")
    assert out2["text"] == "recovered"
    assert len([m for m in svc.history[SOFIA.id] if m["role"] == "user"]) == 1


def test_pause_does_not_block_confirm_with_a_pending_confirmation():
    svc, llm = make([LLMReply(tool_calls=[call("save_draft", interview_id="I-1",
                                               notes="check reasoning")])])
    out = svc.handle_message(MEHDI, "save a draft for I-1")
    assert out["type"] == "confirm"
    pid = out["cards"][0]["pending_id"]
    svc.paused_until[MEHDI.id] = svc.clock() + 600        # ...then the user is paused
    assert svc.paused_until[MEHDI.id] > svc.clock()       # the pause is really active
    # A pending confirmation must survive the pause: confirm is a separate action.
    assert svc.confirm(MEHDI, pid)["type"] == "done"


def test_pause_does_not_block_the_answer_to_a_bot_question():
    svc, llm = make([
        LLMReply(tool_calls=[call("get_scores")]),            # interview_id is missing
        LLMReply(text="Which interview should I look up?"),   # the bot asks a question
        LLMReply(text="Scores for I-1 are in."),              # after the user answers
    ])
    out1 = svc.handle_message(SOFIA, "show me the scores")
    assert svc.awaiting_details.get(SOFIA.id) is True          # the bot awaits an answer
    assert out1["type"] == "message"
    svc.paused_until[SOFIA.id] = svc.clock() + 600             # ...then the user is paused
    out2 = svc.handle_message(SOFIA, "interview I-1")          # the user answers the question
    assert llm.calls == 3                                      # the answer reaches the model
    assert "paused" not in (out2.get("text") or "").lower()     # ...and it is not a pause reply


def test_token_breakdown_is_logged_per_request_with_counts_only():
    svc, llm = make([LLMReply(text="short answer")])
    svc.handle_message(SOFIA, "list my interviews")
    events = [e for e in svc.audit.events if e["event"] == "token_breakdown"]
    assert len(events) == 1                                    # one entry per model request
    b = events[0]["outcome"]
    assert set(b) == {"system_prompt", "tool_descriptions", "history", "answer", "total"}
    assert all(isinstance(v, int) for v in b.values())          # counts only
    assert b["total"] == b["system_prompt"] + b["tool_descriptions"] + b["history"] + b["answer"]
    assert b["system_prompt"] > 0 and b["tool_descriptions"] > 0 and b["answer"] > 0
    # Counts only: no prompt, tool, history or answer content is kept in the log.
    blob = json.dumps(events[0], default=str)
    assert "list my interviews" not in blob                     # the user message is absent
    assert "short answer" not in blob                          # the answer text is absent


def test_token_breakdown_is_logged_for_each_model_request():
    svc, llm = make([
        LLMReply(tool_calls=[call("list_interviews")]),        # step 1: tool call
        LLMReply(text="Here are the interviews."),             # step 2: answer
    ])
    svc.handle_message(SOFIA, "list interviews")
    assert llm.calls == 2
    events = [e for e in svc.audit.events if e["event"] == "token_breakdown"]
    assert len(events) == 2                                    # one per model request
    # The second request carries a longer history (the tool call and its result).
    assert events[1]["outcome"]["history"] > events[0]["outcome"]["history"]
