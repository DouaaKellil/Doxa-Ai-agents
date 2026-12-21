from dataclasses import dataclass, field


@dataclass(frozen=True)
class User:
    id: str
    role: str  # recruiter | internal_evaluator | assessor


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
