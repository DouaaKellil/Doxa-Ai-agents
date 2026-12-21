"""Thin LLM client. Swap providers here and nowhere else."""
import json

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


class OpenAICompatLLM:
    """Works with any OpenAI-compatible endpoint (OpenAI, Groq, OpenRouter, Gemini compat, Ollama...).
    Not tested in this starter: try it with your own key and base_url."""

    def __init__(self, model, base_url=None, api_key=None):
        from openai import OpenAI
        self.client = OpenAI(base_url=base_url, api_key=api_key)
        self.model = model

    def chat(self, system, messages, tools, max_tokens=None):
        msgs = [{"role": "system", "content": system}]
        for m in messages:
            if m["role"] == "assistant" and m.get("tool_calls"):
                msgs.append({
                    "role": "assistant",
                    "content": m.get("content") or None,
                    "tool_calls": [{"id": c.id, "type": "function",
                                    "function": {"name": c.name, "arguments": json.dumps(c.args)}}
                                   for c in m["tool_calls"]],
                })
            elif m["role"] == "assistant":
                msgs.append({"role": "assistant", "content": m.get("content") or ""})
            else:
                msgs.append({k: m[k] for k in ("role", "content", "tool_call_id") if k in m})
        kwargs = {"model": self.model, "messages": msgs,
                  "tools": [{"type": "function", "function": t} for t in tools] or None}
        if max_tokens:
            kwargs["max_tokens"] = max_tokens
        resp = self.client.chat.completions.create(**kwargs)
        msg = resp.choices[0].message
        calls = [ToolCall(c.id, c.function.name, json.loads(c.function.arguments or "{}"))
                 for c in (msg.tool_calls or [])]
        usage = getattr(getattr(resp, "usage", None), "total_tokens", 0) or 0
        return LLMReply(text=msg.content or "", tool_calls=calls, usage=usage)
