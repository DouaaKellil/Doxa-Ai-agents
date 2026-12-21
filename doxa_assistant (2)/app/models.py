from dataclasses import dataclass, field


STAFF_ROLES = frozenset({
    "recruiter",
    "internal_evaluator",
    "assessor",
    "manager",
    "hr",
})


@dataclass(frozen=True)
class User:
    id: str
    role: str  # recruiter | internal_evaluator | assessor | manager | hr


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class LLMReply:
    text: str = ""
    tool_calls: list = field(default_factory=list)
    usage: int = 0
