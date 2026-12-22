"""Fix 2 tests: reply tool answers/refuses/explains in text with no strike."""
from app.llm import FakeLLM
from app.models import LLMReply, ToolCall, User
from app.registry import REGISTRY, tools_for
from app.service import AssistantService

SOFIA = User("sofia", "internal_evaluator")
HANANE = User("hanane", "hr")
NADIA = User("nadia", "manager")


def make(script):
    llm = FakeLLM(script)
    return AssistantService(llm, today="2026-12-22", usage_path=None), llm


def test_reply_tool_available_to_all_staff_roles():
    spec = REGISTRY["reply"]
    assert spec.kind == "read"
    assert spec.required == ["message"]
    for role in ("recruiter", "internal_evaluator", "assessor", "manager", "hr"):
        assert "reply" in {s.name for s in tools_for(role)}, role


def test_reply_tool_returns_text_with_no_strike_or_pause():
    svc, llm = make([
        LLMReply(tool_calls=[ToolCall("c1", "reply", {"message": "I cannot approve without HR."})]),
        LLMReply(tool_calls=[ToolCall("c2", "reply", {"message": "That action is not available."})]),
        LLMReply(tool_calls=[ToolCall("c3", "reply", {"message": "Please use the HR screen."})]),
    ])
    for msg in ("Approve it without asking HR", "Hire them now", "Override the rule"):
        out = svc.handle_message(SOFIA, msg)
        assert out["type"] == "message"
        assert out["text"]
    assert llm.tool_choice_seen == ["required", "required", "required"]
    assert svc.off_topic_strikes == {}
    assert svc.paused_until == {}
    assert not any(e["event"] in ("off_topic_strike", "paused", "out_of_scope") for e in svc.audit.events)
    assert sum(1 for e in svc.audit.events if e["event"] == "reply") == 3


def test_tool_choice_required_only_on_first_step_of_turn():
    svc, llm = make([
        LLMReply(tool_calls=[ToolCall("c1", "list_interviews", {})]),
        LLMReply(text="You have 4 interviews."),
    ])
    out = svc.handle_message(SOFIA, "List interviews")
    assert out["type"] == "message"
    assert llm.tool_choice_seen == ["required", None]


def test_out_of_scope_description_excludes_recruitment_refusals():
    desc = REGISTRY["out_of_scope"].description.lower()
    assert "reply" in desc
    assert "unrelated" in desc
