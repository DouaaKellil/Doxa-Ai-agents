import json

from app.llm import FakeLLM
from app.models import LLMReply, ToolCall, User
from app.registry import REGISTRY
from app.service import AssistantService


MANAGER = User("7", "manager")


class FakeRealBackend:
    """Minimal real backend stand-in for hybrid mode tests."""

    def __init__(self):
        self.created = []
        self.updated = []

    def save_request_draft(self, manager_id, request_id=None, **fields):
        if request_id is None:
            self.created.append((manager_id, dict(fields)))
            return {"id": "R-9", "manager_id": str(manager_id), "status": "DRAFT", **fields}
        self.updated.append((manager_id, request_id, dict(fields)))
        return {"id": request_id, "manager_id": str(manager_id), "status": "DRAFT", **fields}

    def get_request(self, request_id):
        return {"id": request_id, "manager_id": "7", "status": "DRAFT", "title": "Old"}


class HybridBackend:
    hybrid = True

    def __init__(self):
        self.real = FakeRealBackend()

    def __getattr__(self, name):
        return getattr(self.real, name)


class MockLikeBackend:
    """Non-hybrid backend: no preflight enforcement."""

    def __init__(self):
        self.created = []

    def save_request_draft(self, manager_id, request_id=None, **fields):
        self.created.append((manager_id, request_id, dict(fields)))
        return {"id": "R-9", "manager_id": str(manager_id), "status": "DRAFT", **fields}

    def get_request(self, request_id):
        return {"id": request_id, "manager_id": "7", "status": "DRAFT", "title": "Old"}


class RecordingFakeLLM(FakeLLM):
    pass


def tool_messages(svc, user):
    return [json.loads(m["content"]) for m in svc.history[user.id] if m["role"] == "tool"]


def call(name, **args):
    return ToolCall("c1", name, args)


def test_hybrid_create_draft_missing_required_fields_asks_user_no_card():
    backend = HybridBackend()
    svc = AssistantService(
        FakeLLM([
            LLMReply(tool_calls=[call("save_request_draft", title="Data Engineer")]),
            LLMReply(text="I need more details."),
        ]),
        backend=backend,
        today="2026-12-21",
        usage_path=None,
    )

    out = svc.handle_message(MANAGER, "create a draft for Data Engineer")

    assert out["type"] == "message"
    assert svc.pending._items == {}
    assert backend.real.created == []
    tool = tool_messages(svc, MANAGER)[0]
    assert tool["error"] == "missing_params"
    assert any(m.startswith("responsibilities") for m in tool["missing"])
    assert "reason" in tool["missing"]
    assert "location" in tool["missing"]
    assert "positions" in tool["missing"]


def test_hybrid_create_draft_short_responsibilities_asks_user_no_card():
    backend = HybridBackend()
    svc = AssistantService(
        FakeLLM([
            LLMReply(tool_calls=[call(
                "save_request_draft",
                title="Data Engineer",
                reason="Need help",
                positions=1,
                location="Algiers",
                responsibilities="Too short",
                must_have_skills=["python"],
            )]),
            LLMReply(text="Please provide longer responsibilities."),
        ]),
        backend=backend,
        today="2026-12-21",
        usage_path=None,
    )

    out = svc.handle_message(MANAGER, "create draft")

    assert out["type"] == "message"
    assert svc.pending._items == {}
    assert backend.real.created == []
    tool = tool_messages(svc, MANAGER)[0]
    assert tool["error"] == "missing_params"
    assert any(m.startswith("responsibilities") for m in tool["missing"])


def test_hybrid_update_draft_only_checks_changed_fields():
    backend = HybridBackend()
    svc = AssistantService(
        FakeLLM([
            LLMReply(tool_calls=[call("save_request_draft", request_id="R-1", title="New title")]),
        ]),
        backend=backend,
        today="2026-12-21",
        usage_path=None,
    )

    out = svc.handle_message(MANAGER, "rename R-1 to New title")

    assert out["type"] == "confirm"
    assert len(out["cards"]) == 1
    # no creation/update happened before confirmation
    assert backend.real.updated == []


def test_hybrid_update_draft_rejects_short_responsibilities_if_present():
    backend = HybridBackend()
    svc = AssistantService(
        FakeLLM([
            LLMReply(tool_calls=[call("save_request_draft", request_id="R-1", responsibilities="short")]),
            LLMReply(text="Responsibilities are too short."),
        ]),
        backend=backend,
        today="2026-12-21",
        usage_path=None,
    )

    out = svc.handle_message(MANAGER, "update responsibilities")

    assert out["type"] == "message"
    assert svc.pending._items == {}
    tool = tool_messages(svc, MANAGER)[0]
    assert tool["error"] == "missing_params"
    assert any(m.startswith("responsibilities") for m in tool["missing"])


def test_non_hybrid_draft_keeps_existing_lenient_behavior():
    backend = MockLikeBackend()
    svc = AssistantService(
        FakeLLM([
            LLMReply(tool_calls=[call("save_request_draft", title="Data Engineer")]),
        ]),
        backend=backend,
        today="2026-12-21",
        usage_path=None,
    )

    out = svc.handle_message(MANAGER, "create draft")

    assert out["type"] == "confirm"
    assert len(svc.pending._items) == 1
