import os

from app.chat_api import build_llm_from_env
from app.llm import LangChainLLM


class FakeLangChainLLM:
    def __init__(self, model, base_url=None, api_key=None):
        self.model = model
        self.base_url = base_url
        self.api_key = api_key


def test_build_llm_from_env_returns_none_when_missing(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    assert build_llm_from_env() is None


def test_build_llm_from_env_builds_langchain_llm(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "secret-test-key")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_BASE_URL", "http://example.test/v1")
    monkeypatch.setattr("app.chat_api.LangChainLLM", FakeLangChainLLM)

    llm = build_llm_from_env()

    assert isinstance(llm, FakeLangChainLLM)
    assert llm.model == "test-model"
    assert llm.base_url == "http://example.test/v1"
    assert llm.api_key == "secret-test-key"


def test_chat_returns_clear_error_when_model_not_configured(monkeypatch):
    # no service_factory injection: normal path where llm would be auto-built
    from fastapi.testclient import TestClient
    from app.chat_api import create_app

    class FakeBackend:
        def me(self):
            return {"id": 7, "email": "n@example.com", "roles": ["manager"]}

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.setattr("app.chat_api.load_env", lambda: None)

    app = create_app(backend_factory=lambda token: FakeBackend())
    client = TestClient(app)
    r = client.post("/chat", json={"message": "hi", "role": "manager"}, headers={"Authorization": "Bearer tok"})

    assert r.status_code == 503
    assert r.json()["detail"] == "Model is not configured. Set LLM_API_KEY and LLM_MODEL."


def test_create_app_does_not_read_env_when_service_factory_injected(monkeypatch):
    from fastapi.testclient import TestClient
    from app.chat_api import create_app

    class FakeBackend:
        def me(self):
            return {"id": 7, "email": "n@example.com", "roles": ["manager"]}

    class FakeService:
        def __init__(self):
            self.history = {}
            self.audit = type("A", (), {"events": []})()
            self.pending = {}

        def handle_message(self, user, message):
            return {"type": "message", "text": "ok"}

    def boom():
        raise AssertionError("load_env should not be called")

    monkeypatch.setattr("app.chat_api.load_env", boom)
    monkeypatch.setattr("app.chat_api.build_llm_from_env", boom)

    app = create_app(backend_factory=lambda token: FakeBackend(), service_factory=lambda backend: FakeService())
    client = TestClient(app)
    r = client.post("/chat", json={"message": "hi", "role": "manager"}, headers={"Authorization": "Bearer tok"})
    assert r.status_code == 200
    assert r.json()["text"] == "ok"
