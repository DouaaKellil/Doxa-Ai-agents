"""Gap: chat history grows without limit."""
from app.llm import FakeLLM
from app.models import LLMReply, ToolCall, User
from app.service import AssistantService

SOFIA = User("sofia", "internal_evaluator")
RECRUITER = User("ines", "recruiter")


def call(name, **args):
    return ToolCall("c1", name, args)


def test_history_is_bounded_across_turns():
    replies = [LLMReply(text=f"answer {i}") for i in range(10)]
    llm = FakeLLM(replies)
    svc = AssistantService(llm, max_history=6, today="2026-12-21")
    for i in range(10):
        svc.handle_message(SOFIA, f"message {i}")
        hist = svc.history[SOFIA.id]
        assert len(hist) <= 6
        assert hist[0]["role"] != "tool"
    hist = svc.history[SOFIA.id]
    assert hist[-2]["content"] == "message 9"
    assert hist[-1]["content"] == "answer 9"
    assert all(m.get("content") != "message 0" for m in hist)


def test_trimming_does_not_leave_orphan_tool_messages():
    llm = FakeLLM([
        LLMReply(tool_calls=[call("list_interviews")]),
        LLMReply(text="here is the list"),
        LLMReply(text="you are welcome"),
    ])
    svc = AssistantService(llm, max_history=4, today="2026-12-21")
    svc.handle_message(SOFIA, "list interviews")
    assert len(svc.history[SOFIA.id]) == 4

    svc.handle_message(SOFIA, "thanks")
    hist = svc.history[SOFIA.id]
    assert len(hist) <= 4
    assert hist[0]["role"] != "tool"
    for i, m in enumerate(hist):
        if m["role"] == "assistant" and m.get("tool_calls"):
            following = hist[i + 1:]
            assert following and following[0]["role"] == "tool"
    assert hist[-2]["content"] == "thanks"
    assert hist[-1]["content"] == "you are welcome"


def test_confirmation_system_event_also_respects_history_limit():
    llm = FakeLLM([
        LLMReply(tool_calls=[call(
            "shortlist_application", application_id="A-11", reason="meets criteria",
        )]),
    ])
    svc = AssistantService(llm, max_history=2, today="2026-12-21")
    out = svc.handle_message(RECRUITER, "Shortlist A-11.")
    assert out["type"] == "confirm"
    assert len(svc.history[RECRUITER.id]) > 2       # keep the pending task details
    assert svc.confirm(RECRUITER, out["cards"][0]["pending_id"])["type"] == "done"
    hist = svc.history[RECRUITER.id]
    assert len(hist) <= 2
    assert hist[0]["role"] != "tool"
    assert all(not (m["role"] == "assistant" and m.get("tool_calls")) for m in hist)
