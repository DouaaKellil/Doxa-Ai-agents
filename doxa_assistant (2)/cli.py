"""Terminal demo.  Needs an OpenAI-compatible key:
   LLM_API_KEY=... LLM_MODEL=... [LLM_BASE_URL=...] python cli.py --user sofia --role internal_evaluator
"""
import argparse
import os

from app.env import load_env
from app.llm import OpenAICompatLLM
from app.models import User
from app.service import AssistantService

load_env()
ap = argparse.ArgumentParser()
ap.add_argument("--user", default="sofia")
ap.add_argument("--role", default="internal_evaluator",
                choices=["recruiter", "internal_evaluator", "assessor"])
args = ap.parse_args()

if not os.environ.get("LLM_API_KEY"):
    raise SystemExit("Set LLM_API_KEY and LLM_MODEL (and LLM_BASE_URL for non-OpenAI providers).")

svc = AssistantService(OpenAICompatLLM(os.environ["LLM_MODEL"], os.environ.get("LLM_BASE_URL"),
                                       os.environ["LLM_API_KEY"]))
me = User(args.user, args.role)
print(f"Signed in as {me.id} ({me.role}). Ctrl+C to quit.")
while True:
    out = svc.handle_message(me, input("you> "))
    if out["type"] == "confirm":
        for c in out["cards"]:
            print(f"\n  CONFIRM [{c['risk']}] {c['summary']}")
            ans = input("  confirm? (y/n) ").strip().lower()
            print("  ->", svc.confirm(me, c["pending_id"]) if ans == "y" else svc.cancel(me, c["pending_id"]))
    else:
        print("bot>", out["text"])
