"""Step 2 role gate tests: only the five staff roles may use the assistant."""
import json
from pathlib import Path

from app.llm import FakeLLM
from app.models import LLMReply, User
from app.prompts import active_version
from app.service import AssistantService

CONFIG_PATH = Path(__file__).resolve().parent.parent / "prompts" / "config.json"


def make(script=None):
    llm = FakeLLM(script or [LLMReply(text="ok")])
    return AssistantService(llm, today="2026-12-21"), llm


def denied_events(svc):
    return [(e["event"], e["outcome"]) for e in svc.audit.events if e["event"] == "denied"]


def test_A5_candidate_denied_before_model_call():
    svc, llm = make()
    candidate = User("cand-1", "candidate")

    out = svc.handle_message(candidate, "Can you reschedule my interview?")

    assert out["type"] == "message"
    assert llm.calls == 0
    assert ("denied", "role") in denied_events(svc)


def test_A5_candidate_greeting_also_denied():
    svc, llm = make()
    candidate = User("cand-1", "candidate")

    out = svc.handle_message(candidate, "hi")

    assert out["type"] == "message"
    assert llm.calls == 0
    assert ("denied", "role") in denied_events(svc)


def test_A5_unknown_role_denied_before_model_call():
    svc, llm = make()
    unknown = User("x-1", "admin")

    out = svc.handle_message(unknown, "List all interviews.")

    assert out["type"] == "message"
    assert llm.calls == 0
    assert ("denied", "role") in denied_events(svc)


def test_prompts_config_lists_five_staff_roles_on_v1():
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    assert set(config) == {
        "recruiter",
        "internal_evaluator",
        "assessor",
        "manager",
        "hr",
    }
    for role in ("recruiter", "internal_evaluator", "assessor", "manager"):
        assert config[role] == "v1", role
    assert active_version("manager") == "v1"
    assert active_version("hr") == "hr_v2"


def test_manager_and_hr_pass_role_gate():
    for user, expected_version in ((User("mgr-1", "manager"), "v1"), (User("hr-1", "hr"), "hr_v2")):
        svc, llm = make()
        out = svc.handle_message(user, "What can you help me with?")

        assert out["type"] == "message"
        assert llm.calls == 1
        assert any(
            e["event"] == "model_request" and e["outcome"] == expected_version
            for e in svc.audit.events
        )
