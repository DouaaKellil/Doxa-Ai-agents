from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app import llm as llm_module
from app.llm import LangChainLLM
from app.models import ToolCall


def test_langchain_adapter_uses_chatopenai_and_bind_tools(monkeypatch):
    made = {}

    class FakeChatOpenAI:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            made["client"] = self

        def bind_tools(self, tools, **kwargs):
            self.tools = tools
            self.bind_kwargs = kwargs
            client = self

            class Bound:
                def invoke(self, messages):
                    client.messages = messages
                    return AIMessage(
                        content="hi",
                        tool_calls=[{"name": "list_interviews", "args": {}, "id": "c1",
                                     "type": "tool_call"}],
                        usage_metadata={"input_tokens": 3, "output_tokens": 4,
                                         "total_tokens": 7},
                    )

            return Bound()

    monkeypatch.setattr(llm_module, "ChatOpenAI", FakeChatOpenAI)
    client = LangChainLLM("model-x", "http://base", "test-key")
    tools = [{"name": "list_interviews", "description": "d",
              "parameters": {"type": "object", "properties": {}, "required": []}}]
    reply = client.chat("sys", [{"role": "user", "content": "hello"}], tools, max_tokens=50)

    fake = made["client"]
    assert fake.kwargs["model"] == "model-x"
    assert fake.kwargs["base_url"] == "http://base"
    assert fake.kwargs["api_key"] == "test-key"
    assert fake.tools == tools
    assert fake.bind_kwargs == {"max_completion_tokens": 50}
    assert isinstance(fake.messages[0], SystemMessage)
    assert isinstance(fake.messages[1], HumanMessage)
    assert reply.text == "hi"
    assert reply.tool_calls == [ToolCall("c1", "list_interviews", {})]
    assert reply.usage == 7
