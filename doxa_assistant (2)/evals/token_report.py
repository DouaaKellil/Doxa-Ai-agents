"""Per-role token breakdown using the fake model. Counts only; run from doxa_assistant (2)/."""
from app.llm import FakeLLM
from app.models import LLMReply, ToolCall, User
from app.service import AssistantService


def call(name, **args):
    return ToolCall("c1", name, args)


ROLES = [
    ("recruiter", User("ines", "recruiter")),
    ("internal_evaluator", User("sofia", "internal_evaluator")),
    ("assessor", User("mehdi", "assessor")),
]

# A representative two-step interaction: the model calls a read tool, then answers.
MESSAGE = "list interviews"

for role, user in ROLES:
    script = [
        LLMReply(tool_calls=[call("list_interviews")]),
        LLMReply(text="Here are the interviews for this request."),
    ]
    llm = FakeLLM(script)
    svc = AssistantService(llm, today="2026-12-21", usage_path=None)
    svc.handle_message(user, MESSAGE)
    events = [e for e in svc.audit.events if e["event"] == "token_breakdown"]
    tools = llm.seen[0]
    print(f"\n=== {role} (user={user.id}) - {len(tools)} tools offered ===")
    print(f"    tools: {', '.join(tools)}")
    grand = 0
    for i, e in enumerate(events, 1):
        b = e["outcome"]
        grand += b["total"]
        print(f"    request {i}: system_prompt={b['system_prompt']:>5}  "
              f"tool_descriptions={b['tool_descriptions']:>5}  history={b['history']:>5}  "
              f"answer={b['answer']:>4}  total={b['total']:>5}")
    print(f"    -> tokens for this message (all requests): {grand}")