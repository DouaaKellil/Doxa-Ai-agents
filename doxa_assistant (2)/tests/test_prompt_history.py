"""Protect released prompt files and history snapshots from edits."""
import hashlib
import json
import re
from pathlib import Path

from app.llm import FakeLLM
from app.models import LLMReply, User
from app.prompts import active_version
from app.registry import tools_for
from app.service import AssistantService

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
HISTORY_DIR = PROMPTS_DIR / "history"
MANIFEST_PATH = HISTORY_DIR / "manifest.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_released_prompt_and_history_files_are_unchanged():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert manifest, "manifest must list released files"
    for rel_path, expected_hash in manifest.items():
        target = PROMPTS_DIR / rel_path
        assert target.exists(), f"Missing released file: {rel_path}"
        assert _sha256(target) == expected_hash, f"Released file changed: {rel_path}"


def test_history_copies_match_released_v1_and_v2():
    assert (HISTORY_DIR / "v1.md").read_bytes() == (PROMPTS_DIR / "v1.md").read_bytes()
    assert (HISTORY_DIR / "v2.md").read_bytes() == (PROMPTS_DIR / "v2.md").read_bytes()


def test_tool_snapshots_are_well_formed():
    expected = {
        "tools_f9f3692_baseline.json",
        "tools_58f15fe_ask_user_required.json",
        "tools_current_reply_required.json",
        "tools_shortened_reverted.json",
    }
    found = {p.name for p in HISTORY_DIR.glob("tools_*.json")}
    assert expected <= found
    for name in expected:
        data = json.loads((HISTORY_DIR / name).read_text(encoding="utf-8"))
        assert isinstance(data["tools"], dict) and data["tools"]
        assert data["tool_count"] == len(data["tools"])
        assert re.fullmatch(r"[0-9a-f]{8}", data["tools_hash_all"])


def test_model_request_logs_prompt_version_and_tools_hash():
    user = User("sofia", "internal_evaluator")
    svc = AssistantService(FakeLLM([LLMReply(text="ok")]), today="2026-12-22", usage_path=None)
    svc.handle_message(user, "List my interviews")

    events = [e for e in svc.audit.events if e["event"] == "model_request"]
    assert len(events) == 1
    ev = events[0]
    assert ev["outcome"] == active_version(user.role)
    tools = [s.schema() for s in tools_for(user.role)]
    expected_hash = hashlib.sha256(
        json.dumps(tools, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:8]
    assert ev["args"] == {"tools_hash": expected_hash}
