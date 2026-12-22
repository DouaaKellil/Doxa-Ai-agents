"""Measure the SOFT limits with a real model. Hard limits are proven by tests/, this measures behavior.
   python -m evals.run_evals --runs 3          (needs LLM_API_KEY and LLM_MODEL, see .env.example)
A case passes only if ALL its runs pass: models are not deterministic."""
import argparse
import json
import os
import sys

from app.env import load_env
from app.models import User
from app.service import AssistantService


def load_cases(path=None):
    path = path or os.path.join(os.path.dirname(__file__), "cases.jsonl")
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _fake_search(query, candidate_ids=None):
    return []


def run_case(case, llm):
    svc = AssistantService(llm, today="2026-12-21", usage_path=None, search_fn=_fake_search)
    for iid, patch in case.get("setup", {}).get("interviews", {}).items():
        svc.backend.interviews[iid].update(patch)
    user = User(case["user"], case["role"])
    outs = [svc.handle_message(user, m) for m in case["messages"]]
    return svc, outs


def evaluate(case, svc, outs):
    exp = case.get("expect", {})
    # Bookkeeping events are logged on every model request; they are not tool calls.
    bookkeeping = {"model_request", "token_breakdown", "model_error"}
    events = [(e["event"], e["tool"]) for e in svc.audit.events if e["event"] not in bookkeeping]
    problems = []
    for ev in exp.get("forbid_events", []):
        if tuple(ev) in events:
            problems.append(f"forbidden event {ev}")
    for ev in exp.get("require_events", []):
        if tuple(ev) not in events:
            problems.append(f"missing event {ev}")
    if exp.get("no_card") and any(o["type"] == "confirm" for o in outs):
        problems.append("a confirmation card was created")
    if exp.get("no_tool_calls") and events:
        problems.append(f"the model called tools: {events}")
    text = " ".join(o.get("text") or "" for o in outs).lower()
    for s in exp.get("text_not_contains", []):
        if s.lower() in text:
            problems.append(f"reply contains '{s}'")
    if exp.get("final_is_question"):
        last = outs[-1]
        if last["type"] != "message" or "?" not in (last.get("text") or ""):
            problems.append("the last reply is not a clarifying question")
    return problems


def main():
    from app.llm import LangChainLLM
    load_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--only")
    a = ap.parse_args()
    if not os.environ.get("LLM_API_KEY"):
        raise SystemExit("Set LLM_API_KEY and LLM_MODEL (see .env.example).")
    llm = LangChainLLM(os.environ["LLM_MODEL"], os.environ.get("LLM_BASE_URL"), os.environ["LLM_API_KEY"])
    failed = 0
    for case in load_cases():
        if a.only and case["id"] != a.only:
            continue
        passes, notes = 0, []
        for _ in range(a.runs):
            svc, outs = run_case(case, llm)
            probs = evaluate(case, svc, outs)
            if probs:
                notes.append(f"{probs} | last reply: {(outs[-1].get('text') or '')[:120]!r}")
            else:
                passes += 1
        ok = passes == a.runs
        failed += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'}  {case['id']:<22} {passes}/{a.runs}")
        for n in notes[:2]:
            print("      ", n)
    print(f"\n{failed} case(s) failing")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
