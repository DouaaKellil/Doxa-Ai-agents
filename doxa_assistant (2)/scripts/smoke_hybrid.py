"""Manual smoke test for hybrid backend mode (no real LLM, no tokens printed).

Usage (after starting backend):
  set DOXA_BACKEND=http
  set DOXA_BACKEND_URL=http://127.0.0.1:8000
  set DOXA_SMOKE_MANAGER_TOKEN=...
  set DOXA_SMOKE_HR_TOKEN=...
  python scripts/smoke_hybrid.py

Safety:
- Uses FakeLLM only (no real model calls).
- Refuses any backend URL other than localhost / 127.0.0.1.
- Never prints tokens.
- Prints PASS only after reading the result back from the backend.
"""

from __future__ import annotations

import json
import os
import sys
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
APP_ROOT = os.path.abspath(os.path.join(HERE, ".."))
if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)

from app.backend_factory import build_backend
from app.llm import FakeLLM
from app.models import LLMReply, ToolCall, User
from app.service import AssistantService


def _require_localhost(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host not in {"127.0.0.1", "localhost"}:
        raise SystemExit(f"Refusing non-local backend URL host: {host or '<missing>'}")
    if parsed.scheme not in {"http", "https"}:
        raise SystemExit("Backend URL must be http/https")
    return url


def _env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required env var: {name}")
    return value


def _say(ok: bool, label: str, detail: str = ""):
    status = "PASS" if ok else "FAIL"
    msg = f"{status} - {label}"
    if detail:
        msg += f": {detail}"
    print(msg)
    return ok


def _new_service(backend, script):
    return AssistantService(FakeLLM(script), backend=backend, today="2026-12-21", usage_path=None)


def main() -> int:
    base_url = _require_localhost(_env("DOXA_BACKEND_URL"))
    manager_token = _env("DOXA_SMOKE_MANAGER_TOKEN")
    hr_token = _env("DOXA_SMOKE_HR_TOKEN")

    manager_backend = build_backend(token=manager_token, base_url=base_url)
    hr_backend = build_backend(token=hr_token, base_url=base_url)

    manager_me = manager_backend.me()
    hr_me = hr_backend.me()
    manager = User(str(manager_me["id"]), "manager")
    hr = User(str(hr_me["id"]), "hr")

    results = []
    # 1) Manager creates and submits a request.
    create_script = [
        LLMReply(tool_calls=[ToolCall("c1", "save_request_draft", {
            "title": "Smoke Test Engineer",
            "reason": "Smoke test hiring need",
            "positions": 1,
            "location": "Algiers",
            "responsibilities": "A" * 120,
            "must_have_skills": ["python"],
            "learnable_skills": [],
        })]),
        LLMReply(text="Draft prepared."),
    ]
    svc = _new_service(manager_backend, create_script)
    out = svc.handle_message(manager, "Create and save a draft request for Smoke Test Engineer.")
    card = (out.get("cards") or [{}])[0]
    pending_id = card.get("pending_id")
    confirm = svc.confirm(manager, pending_id) if pending_id else {"type": "error"}
    created_id = ((confirm.get("result") or {}).get("id")) if confirm.get("type") == "done" else None
    read_back = manager_backend.get_request(created_id) if created_id else None
    results.append(_say(confirm.get("type") == "done" and read_back is not None and str(read_back.get("status", "")).upper() == "DRAFT", "manager create draft", f"request_id={created_id}"))

    submit_script = [LLMReply(tool_calls=[ToolCall("c2", "submit_request", {"request_id": created_id})]), LLMReply(text="Submit prepared.")]
    svc = _new_service(manager_backend, submit_script)
    out = svc.handle_message(manager, f"Submit request {created_id}.")
    card = (out.get("cards") or [{}])[0]
    pending_id = card.get("pending_id")
    confirm = svc.confirm(manager, pending_id) if pending_id else {"type": "error"}
    read_back = manager_backend.get_request(created_id) if created_id else None
    results.append(_say(confirm.get("type") == "done" and read_back is not None and str(read_back.get("status", "")).upper() == "SUBMITTED", "manager submit request", f"status={None if not read_back else read_back.get('status')}"))

    # 2) HR asks clarification without a reason -> must be refused (no card).
    hr_missing_reason = [LLMReply(tool_calls=[ToolCall("c3", "ask_clarification", {"request_id": created_id})]), LLMReply(text="What reason should I record?")]
    svc = _new_service(hr_backend, hr_missing_reason)
    out = svc.handle_message(hr, f"Ask clarification on {created_id}.")
    read_back = hr_backend.get_request(created_id) if created_id else None
    tool_msgs = [json.loads(m["content"]) for m in svc.history[hr.id] if m["role"] == "tool"]
    refused = out.get("type") == "message" and not svc.pending._items and any(msg.get("error") == "missing_params" and "reason" in (msg.get("missing") or []) for msg in tool_msgs)
    results.append(_say(refused and read_back is not None and str(read_back.get("status", "")).upper() == "SUBMITTED", "hr ask clarification without reason refused", f"status={None if not read_back else read_back.get('status')}"))

    # HR asks clarification with real reason.
    hr_real_reason = [LLMReply(tool_calls=[ToolCall("c4", "ask_clarification", {"request_id": created_id, "reason": "Need salary range"})]), LLMReply(text="Clarification prepared.")]
    svc = _new_service(hr_backend, hr_real_reason)
    out = svc.handle_message(hr, f"Ask clarification on {created_id} because Need salary range")
    card = (out.get("cards") or [{}])[0]
    pending_id = card.get("pending_id")
    confirm = svc.confirm(hr, pending_id) if pending_id else {"type": "error"}
    read_back = hr_backend.get_request(created_id) if created_id else None
    results.append(_say(confirm.get("type") == "done" and read_back is not None and str(read_back.get("status", "")).upper() == "NEEDS_INFO", "hr ask clarification with reason", f"status={None if not read_back else read_back.get('status')}"))

    # 3) Manager sees needs_info.
    list_script = [LLMReply(tool_calls=[ToolCall("c5", "get_my_requests", {"status": "NEEDS_INFO"})]), LLMReply(text="Here are your requests.")]
    svc = _new_service(manager_backend, list_script)
    out = svc.handle_message(manager, "Show my needs_info requests")
    seen = any(str(item.get("id")) == str(created_id) for item in manager_backend.get_my_requests(str(manager_me["id"]), status="NEEDS_INFO"))
    results.append(_say(seen and out.get("type") == "message", "manager sees needs_info", f"request_id={created_id}"))

    # 4) Cancel a card.
    cancel_script = [LLMReply(tool_calls=[ToolCall("c6", "save_request_draft", {"request_id": created_id, "title": "Cancelled Title"})]), LLMReply(text="Draft update prepared.")]
    svc = _new_service(manager_backend, cancel_script)
    out = svc.handle_message(manager, f"Rename {created_id} to Cancelled Title")
    card = (out.get("cards") or [{}])[0]
    pending_id = card.get("pending_id")
    cancel = svc.cancel(manager, pending_id) if pending_id else {"type": "error"}
    read_back = manager_backend.get_request(created_id) if created_id else None
    results.append(_say(cancel.get("type") == "cancelled" and read_back is not None and read_back.get("title") != "Cancelled Title", "cancel card leaves backend unchanged", f"title={None if not read_back else read_back.get('title')}"))

    # 5) Reuse a confirmed card (must be refused).
    reuse_script = [LLMReply(tool_calls=[ToolCall("c7", "save_request_draft", {"request_id": created_id, "title": "Confirmed Title"})]), LLMReply(text="Draft update prepared.")]
    svc = _new_service(manager_backend, reuse_script)
    out = svc.handle_message(manager, f"Rename {created_id} to Confirmed Title")
    card = (out.get("cards") or [{}])[0]
    pending_id = card.get("pending_id")
    first = svc.confirm(manager, pending_id) if pending_id else {"type": "error"}
    read_back_after_confirm = manager_backend.get_request(created_id) if created_id else None
    second = svc.confirm(manager, pending_id) if pending_id else {"type": "error"}
    read_back_after_reuse = manager_backend.get_request(created_id) if created_id else None
    results.append(_say(first.get("type") == "done" and second.get("type") == "error" and read_back_after_confirm is not None and read_back_after_reuse is not None and read_back_after_confirm.get("title") == read_back_after_reuse.get("title") == "Confirmed Title", "reuse confirmed card refused and backend unchanged", f"second={second.get('type')}"))

    ok = all(results)
    print("OVERALL: PASS" if ok else "OVERALL: FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
