"""Thin LLM client. Swap providers here and nowhere else."""
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI

from .models import LLMReply, ToolCall


class FakeLLM:
    """Scripted replies, for tests and offline demos. Also records which tools it was offered."""

    def __init__(self, script, repeat_last=False):
        self.script = list(script)
        self.repeat_last = repeat_last
        self.seen = []      # tool names offered at each call
        self.max_tokens_seen = []
        self.calls = 0

    def chat(self, system, messages, tools, max_tokens=None):
        self.seen.append([t["name"] for t in tools])
        self.max_tokens_seen.append(max_tokens)
        self.calls += 1
        if self.repeat_last and len(self.script) == 1:
            return self.script[0]
        if self.script:
            return self.script.pop(0)
        return LLMReply(text="(script ended)")


class LangChainLLM:
    """LangChain ChatOpenAI adapter. The service still checks and runs every tool call."""

    def __init__(self, model, base_url=None, api_key=None):
        self.llm = ChatOpenAI(model=model, base_url=base_url, api_key=api_key)

    @staticmethod
    def _messages(system, messages):
        out = [SystemMessage(content=system)]
        for m in messages:
            if m["role"] == "assistant":
                calls = [
                    {"name": c.name, "args": c.args, "id": c.id, "type": "tool_call"}
                    for c in (m.get("tool_calls") or [])
                ]
                out.append(AIMessage(content=m.get("content") or "", tool_calls=calls))
            elif m["role"] == "tool":
                out.append(ToolMessage(content=m.get("content") or "",
                                       tool_call_id=m.get("tool_call_id", "")))
            else:
                out.append(HumanMessage(content=m.get("content") or ""))
        return out

    def chat(self, system, messages, tools, max_tokens=None):
        kwargs = {"max_completion_tokens": max_tokens} if max_tokens else {}
        bound = self.llm.bind_tools(tools, **kwargs) if tools else self.llm.bind(**kwargs)
        reply = bound.invoke(self._messages(system, messages))
        calls = [
            ToolCall(call["id"], call["name"], call.get("args") or {})
            for call in (reply.tool_calls or [])
        ]
        usage = (getattr(reply, "usage_metadata", None) or {}).get("total_tokens", 0) or 0
        if not usage:
            token_usage = (getattr(reply, "response_metadata", None) or {}).get("token_usage", {})
            usage = token_usage.get("total_tokens", 0) or 0
        text = reply.content if isinstance(reply.content, str) else str(reply.content)
        return LLMReply(text=text, tool_calls=calls, usage=usage)


OpenAICompatLLM = LangChainLLM
