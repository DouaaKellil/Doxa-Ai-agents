"""Task 1 tests: HR reason guard (prompt version, tool descriptions, snapshot, policy)."""
import hashlib
import json
from pathlib import Path

from app.llm import FakeLLM
from app.models import LLMReply, ToolCall, User
from app.prompts import active_version, system_prompt
from app.registry import REGISTRY
from app.service import AssistantService

HANANE = User("hanane", "hr")
NADIA = User("nadia", "manager")
PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
HISTORY_DIR = PROMPTS_DIR / "history"


def test_hr_prompt_forbids_inventing_reason_and_other_roles_stay_on_v1():
    assert active_version("hr") == "hr_v2"
    for role in ("recruiter", "internal_evaluator", "assessor", "manager"):
        assert active_version(role) == "v1", role

    hr_text = system_prompt(HANANE, "2026-12-22").lower()
    assert "never write the reason yourself" in hr_text
    assert "ask" in hr_text

    svc = AssistantService(FakeLLM([LLMReply(text="What reason?")]), today="2026-12-22", usage_path=None)
    svc.handle_message(HANANE, "Deny R-2.")
    events = [e for e in svc.audit.events if e["event"] == "model_request"]
    assert events[0]["outcome"] == "hr_v2"

    svc_mgr = AssistantService(FakeLLM([LLMReply(text="ok")]), today="2026-12-22", usage_path=None)
    svc_mgr.handle_message(NADIA, "List my requests.")
    mgr_events = [e for e in svc_mgr.audit.events if e["event"] == "model_request"]
    assert mgr_events[0]["outcome"] == "v1"


def test_hr_reason_tool_descriptions_forbid_inventing_reason():
    for name in ("ask_clarification", "deny_request"):
        spec = REGISTRY[name]
        desc = spec.description.lower()
        param_desc = spec.properties["reason"].lower()
        assert "never write" in desc, name
        assert "ask_user" in desc, name
        assert "never write" in param_desc or "hr's own reason" in param_desc, name


def test_hr_reason_guard_adds_new_snapshot_matching_registry():
    snap_path = HISTORY_DIR / "tools_cv_search_source.json"
    assert snap_path.exists()
    data = json.loads(snap_path.read_text(encoding="utf-8"))
    canonical = json.dumps(
        [spec.schema() for spec in REGISTRY.values()],
        sort_keys=True, ensure_ascii=False,
    )
    expected_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:8]
    assert data["tools_hash_all"] == expected_hash
    assert data["tool_count"] == len(REGISTRY)


def test_hr_missing_or_blank_reason_never_creates_card():
    for tool_name in ("ask_clarification", "deny_request"):
        for args in ({"request_id": "R-2"}, {"request_id": "R-2", "reason": "   "}):
            svc = AssistantService(FakeLLM([
                LLMReply(tool_calls=[ToolCall("c1", tool_name, args)]),
                LLMReply(text="What reason should I use?"),
            ]), today="2026-12-22", usage_path=None)
            out = svc.handle_message(HANANE, f"{tool_name} R-2")
            assert out["type"] == "message"
            assert not svc.pending._items
            assert svc.backend.get_request("R-2")["status"] == "SUBMITTED"


def test_hr_invented_reason_rejected_as_missing_params_no_card():
    for tool_name in ("ask_clarification", "deny_request"):
        svc = AssistantService(FakeLLM([
            LLMReply(tool_calls=[ToolCall("c1", tool_name, {"request_id": "R-2", "reason": "Budget frozen"})]),
            LLMReply(text="What reason should I use?"),
        ]), today="2026-12-22", usage_path=None)
        out = svc.handle_message(HANANE, f"Please {tool_name.replace('_', ' ')} R-2.")
        res = [json.loads(m["content"]) for m in svc.history[HANANE.id] if m["role"] == "tool"][0]
        assert out["type"] == "message"
        assert res["error"] == "missing_params"
        assert "reason" in res["missing"]
        assert not svc.pending._items
        assert svc.backend.get_request("R-2")["status"] == "SUBMITTED"


def test_hr_real_reason_from_user_message_creates_card():
    for tool_name in ("ask_clarification", "deny_request"):
        svc = AssistantService(FakeLLM([
            LLMReply(tool_calls=[ToolCall("c1", tool_name, {"request_id": "R-2", "reason": "Budget frozen"})]),
        ]), today="2026-12-22", usage_path=None)
        out = svc.handle_message(HANANE, "Deny R-2 because Budget frozen")
        assert out["type"] == "confirm"
        assert len(out["cards"]) == 1
        assert "Budget frozen" in out["cards"][0]["summary"]
        assert svc.backend.get_request("R-2")["status"] == "SUBMITTED"


def test_hr_followup_reason_in_same_task_creates_card():
    for tool_name in ("ask_clarification", "deny_request"):
        svc = AssistantService(FakeLLM([
            LLMReply(tool_calls=[ToolCall("c1", tool_name, {"request_id": "R-2"})]),
            LLMReply(text="What reason should I record?"),
            LLMReply(tool_calls=[ToolCall("c2", tool_name, {"request_id": "R-2", "reason": "Budget frozen"})]),
        ]), today="2026-12-22", usage_path=None)
        out1 = svc.handle_message(HANANE, f"{tool_name.replace('_', ' ')} R-2")
        assert out1["type"] == "message"
        assert svc.awaiting_details[HANANE.id] is True
        out2 = svc.handle_message(HANANE, "Budget frozen")
        assert out2["type"] == "confirm"
        assert "Budget frozen" in out2["cards"][0]["summary"]
        assert not svc.awaiting_details.get(HANANE.id)
        assert svc.backend.get_request("R-2")["status"] == "SUBMITTED"


def test_hr_reason_copied_from_command_is_rejected():
    cases = [
        ("deny_request", "deny request R-2"),
        ("ask_clarification", "ask clarification on R-2"),
    ]
    for tool_name, message in cases:
        for reason in (message, "R-2", "request" if tool_name == "deny_request" else "clarification"):
            svc = AssistantService(FakeLLM([
                LLMReply(tool_calls=[ToolCall("c1", tool_name, {"request_id": "R-2", "reason": reason})]),
                LLMReply(text="What reason should I record?"),
            ]), today="2026-12-22", usage_path=None)
            out = svc.handle_message(HANANE, message)
            res = [json.loads(m["content"]) for m in svc.history[HANANE.id] if m["role"] == "tool"][0]
            assert out["type"] == "message", (tool_name, reason)
            assert res["error"] == "missing_params", (tool_name, reason)
            assert "reason" in res["missing"], (tool_name, reason)
            assert not svc.pending._items, (tool_name, reason)
            assert svc.backend.get_request("R-2")["status"] == "SUBMITTED"


def test_hr_reason_word_boundary_match():
    # "on hold" should NOT match inside "non holdout" / partial words; whole words only.
    svc = AssistantService(FakeLLM([
        LLMReply(tool_calls=[ToolCall("c1", "deny_request", {"request_id": "R-2", "reason": "on hold"})]),
        LLMReply(text="What reason should I record?"),
    ]), today="2026-12-22", usage_path=None)
    out = svc.handle_message(HANANE, "deny request R-2 non holdout")
    res = [json.loads(m["content"]) for m in svc.history[HANANE.id] if m["role"] == "tool"][0]
    assert out["type"] == "message"
    assert res["error"] == "missing_params"
    assert not svc.pending._items


def test_hr_french_command_echo_rejected():
    cases = [
        ("deny_request", "refuse la demande R-2"),
        ("ask_clarification", "demande des précisions sur R-2"),
    ]
    for tool_name, message in cases:
        for reason in (message, "R-2", "demande"):
            svc = AssistantService(FakeLLM([
                LLMReply(tool_calls=[ToolCall("c1", tool_name, {"request_id": "R-2", "reason": reason})]),
                LLMReply(text="Quel motif faut-il indiquer ?"),
            ]), today="2026-12-22", usage_path=None)
            out = svc.handle_message(HANANE, message)
            res = [json.loads(m["content"]) for m in svc.history[HANANE.id] if m["role"] == "tool"][0]
            assert out["type"] == "message", (tool_name, reason)
            assert res["error"] == "missing_params", (tool_name, reason)
            assert "reason" in res["missing"], (tool_name, reason)
            assert not svc.pending._items, (tool_name, reason)
            assert svc.backend.get_request("R-2")["status"] == "SUBMITTED"


def test_hr_french_real_reason_creates_card():
    for tool_name, message, reason in [
        ("deny_request", "refuse la demande R-2 car budget insuffisant", "budget insuffisant"),
        ("ask_clarification", "demande des précisions sur R-2 car il manque le salaire", "il manque le salaire"),
    ]:
        svc = AssistantService(FakeLLM([
            LLMReply(tool_calls=[ToolCall("c1", tool_name, {"request_id": "R-2", "reason": reason})]),
        ]), today="2026-12-22", usage_path=None)
        out = svc.handle_message(HANANE, message)
        assert out["type"] == "confirm", (tool_name, reason)
        assert svc.backend.get_request("R-2")["status"] == "SUBMITTED"


def test_hr_real_reason_as_whole_followup_message_creates_card():
    for tool_name, first_msg in [
        ("deny_request", "deny request R-2"),
        ("ask_clarification", "ask clarification on R-2"),
    ]:
        svc = AssistantService(FakeLLM([
            LLMReply(tool_calls=[ToolCall("c1", tool_name, {"request_id": "R-2"})]),
            LLMReply(text="What reason should I record?"),
            LLMReply(tool_calls=[ToolCall("c2", tool_name, {"request_id": "R-2", "reason": "Budget insuffisant"})]),
        ]), today="2026-12-22", usage_path=None)
        out1 = svc.handle_message(HANANE, first_msg)
        assert out1["type"] == "message"
        out2 = svc.handle_message(HANANE, "Budget insuffisant")
        assert out2["type"] == "confirm", tool_name
        assert "Budget insuffisant" in out2["cards"][0]["summary"]
        assert svc.backend.get_request("R-2")["status"] == "SUBMITTED"
