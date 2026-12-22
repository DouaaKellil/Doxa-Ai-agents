import json
import os
import sys
from pathlib import Path

from app.models import LLMReply, ToolCall, User
from app.service import AssistantService

RECRUITER = User("ines", "recruiter")
MEHDI = User("mehdi", "assessor")


class FakeLLM:
    def __init__(self, script, repeat_last=False):
        self.script = list(script)
        self.repeat_last = repeat_last

    def chat(self, system, messages, tools, max_tokens=None, tool_choice=None):
        if self.repeat_last and len(self.script) == 1:
            return self.script[0]
        if self.script:
            return self.script.pop(0)
        return LLMReply(text="(script ended)")


def call(name, **args):
    return ToolCall("c1", name, args)


def make_service(script, retriever, **kw):
    kw.setdefault("today", "2026-12-21")
    kw.setdefault("usage_path", None)
    return AssistantService(FakeLLM(script), search_fn=retriever, **kw)


def tool_messages(svc, user):
    return [json.loads(m["content"]) for m in svc.history[user.id] if m["role"] == "tool"]


def _candidate_ids(call):
    # adapter passes candidate_ids=...; allow positional too
    if "candidate_ids" in call:
        return list(call["candidate_ids"])
    if len(call.get("args", [])) > 1:
        return list(call["args"][1])
    return None


class RecordingSearch:
    def __init__(self, passages=None, fail=False):
        self.passages = list(passages or [])
        self.calls = []
        self.fail = fail

    def __call__(self, query, candidate_ids=None, **kw):
        self.calls.append({"query": query, "candidate_ids": list(candidate_ids or []), **kw})
        if self.fail:
            raise RuntimeError("index missing")
        allowed = set(candidate_ids or [])
        return [p for p in self.passages if p.get("candidate_id") in allowed]


def test_recruiter_gets_passages_with_source():
    search = RecordingSearch([
        {"candidate_id": "CV-0001", "text": "Python and SQL projects", "source": "CV-0001.pdf", "page": None,
         "suggestion": "CV-0001.pdf"},
    ])
    os.environ["DOXA_RAG"] = "on"
    try:
        from app.mock_backend import MockBackend
        svc = make_service([
            LLMReply(tool_calls=[call("search_documents", query="python")]),
            LLMReply(text="found"),
        ], search, backend=MockBackend())
    finally:
        os.environ.pop("DOXA_RAG", None)

    out = svc.handle_message(RECRUITER, "find python")
    assert out["type"] == "message"
    data = tool_messages(svc, RECRUITER)[0]["data"]
    assert data["denied"] is False
    assert len(data["results"]) == 1
    result = data["results"][0]
    assert result["candidate_id"] == "CV-0001"
    assert result.get("source") == "CV-0001.pdf"
    assert result.get("suggestion") == "CV-0001.pdf"
    assert "Python" in result["quote"]
    assert search.calls
    ids = search.calls[0]["candidate_ids"]
    assert "CV-0001" in ids
    assert "CV-0400" in ids
    # original mock candidates remain accessible to recruiter; CV demo adds 400 more
    assert len(ids) == 405


def test_assessor_sees_only_assigned_active_interviews():
    search = RecordingSearch([
        {"candidate_id": "CV-0001", "text": "assigned", "source": "CV-0001.pdf", "suggestion": "CV-0001.pdf"},
        {"candidate_id": "CV-0099", "text": "not assigned", "source": "CV-0099.pdf", "suggestion": "CV-0099.pdf"},
    ])
    os.environ["DOXA_RAG"] = "on"
    try:
        from app.mock_backend import MockBackend
        svc = make_service([
            LLMReply(tool_calls=[call("search_documents", query="skills")]),
            LLMReply(text="ok"),
        ], search, backend=MockBackend())
    finally:
        os.environ.pop("DOXA_RAG", None)

    svc.handle_message(MEHDI, "search skills")
    data = tool_messages(svc, MEHDI)[0]["data"]
    assert [r["candidate_id"] for r in data["results"]] == ["CV-0001"]
    assert search.calls[0]["candidate_ids"] == ["C-11", "C-12", "CV-0001", "CV-0002"]


def test_access_ends_after_cancel_or_completion():
    os.environ["DOXA_RAG"] = "on"
    try:
        from app.mock_backend import MockBackend

        # cancelled
        backend = MockBackend()
        backend.interviews["I-CV-1"]["status"] = "CANCELLED"
        search = RecordingSearch([{"candidate_id": "CV-0001", "text": "x", "source": "CV-0001.pdf"}])
        svc = make_service([
            LLMReply(tool_calls=[call("search_documents", query="x")]),
            LLMReply(text="ok"),
        ], search, backend=backend)
        svc.handle_message(MEHDI, "search")
        data = tool_messages(svc, MEHDI)[0]["data"]
        assert search.calls[0]["candidate_ids"] == ["C-11", "C-12", "CV-0002"]
        assert data["results"] == []

        # completed
        backend = MockBackend()
        backend.interviews["I-CV-2"]["status"] = "COMPLETED"
        search = RecordingSearch([{"candidate_id": "CV-0002", "text": "x", "source": "CV-0002.pdf"}])
        svc = make_service([
            LLMReply(tool_calls=[call("search_documents", query="x")]),
            LLMReply(text="ok"),
        ], search, backend=backend)
        svc.handle_message(MEHDI, "search")
        data = tool_messages(svc, MEHDI)[0]["data"]
        assert search.calls[0]["candidate_ids"] == ["C-11", "C-12", "CV-0001"]
        assert data["results"] == []
    finally:
        os.environ.pop("DOXA_RAG", None)


def test_no_permission_means_no_search():
    search = RecordingSearch([{"candidate_id": "CV-0001", "text": "x", "source": "CV-0001.pdf"}])
    os.environ["DOXA_RAG"] = "on"
    try:
        from app.mock_backend import MockBackend
        svc = make_service([
            LLMReply(tool_calls=[call("search_documents", query="x")]),
            LLMReply(text="ok"),
        ], search, backend=MockBackend())
    finally:
        os.environ.pop("DOXA_RAG", None)

    ghost = User("nobody", "assessor")
    svc.handle_message(ghost, "search")
    data = tool_messages(svc, ghost)[0]["data"]
    assert data["denied"] is True
    assert data["results"] == []
    assert search.calls == []


def test_server_start_wires_retriever(monkeypatch):
    os.environ["DOXA_RAG"] = "on"
    captured = {}

    class FakeBackend:
        def me(self):
            return {"id": 7, "roles": ["recruiter"]}

    real_init = AssistantService.__init__

    def spy_init(self, *args, **kwargs):
        captured["search_fn"] = kwargs.get("search_fn")
        return real_init(self, *args, **kwargs)

    monkeypatch.setattr(AssistantService, "__init__", spy_init)
    try:
        from app.chat_api import create_app
        from fastapi.testclient import TestClient

        app = create_app(backend_factory=lambda token: FakeBackend(), llm=FakeLLM([]))
        client = TestClient(app)
        # trigger service creation
        r = client.post("/chat", json={"message": "hello", "role": "recruiter"},
                        headers={"Authorization": "Bearer tok"})
        assert r.status_code == 200
    finally:
        os.environ.pop("DOXA_RAG", None)

    assert captured.get("search_fn") is not None
    assert callable(captured["search_fn"])


def test_server_start_without_rag_has_no_retriever(monkeypatch):
    os.environ.pop("DOXA_RAG", None)
    captured = {}

    class FakeBackend:
        def me(self):
            return {"id": 7, "roles": ["recruiter"]}

    real_init = AssistantService.__init__

    def spy_init(self, *args, **kwargs):
        captured["search_fn"] = kwargs.get("search_fn")
        return real_init(self, *args, **kwargs)

    monkeypatch.setattr(AssistantService, "__init__", spy_init)
    from app.chat_api import create_app
    from fastapi.testclient import TestClient

    app = create_app(backend_factory=lambda token: FakeBackend(), llm=FakeLLM([]))
    client = TestClient(app)
    r = client.post("/chat", json={"message": "hello", "role": "recruiter"},
                    headers={"Authorization": "Bearer tok"})
    assert r.status_code == 200
    assert captured.get("search_fn") is None


def test_missing_index_returns_search_unavailable_not_crash():
    os.environ["DOXA_RAG"] = "on"
    try:
        from app.mock_backend import MockBackend
        from app.cv_search import search_cv_documents

        def broken_search(query, candidate_ids):
            return search_cv_documents(query, candidate_ids, storage_path="C:/definitely/missing/index")

        svc = make_service([
            LLMReply(tool_calls=[call("search_documents", query="python")]),
            LLMReply(text="unavailable"),
        ], broken_search, backend=MockBackend())
        out = svc.handle_message(MEHDI, "find python")
        data = tool_messages(svc, MEHDI)[0]["data"]
        assert out["type"] == "message"
        assert data["error"] == "search_unavailable"
        assert data["results"] == []
    finally:
        os.environ.pop("DOXA_RAG", None)


def test_real_retriever_through_adapter_on_temporary_index(tmp_path):
    # Uses her real embedder/store/retriever code on a temp index only.
    # Requires the local embedding model to be available (cached or downloadable).
    repo_root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repo_root))
    try:
        from ai_agent.embedder import embed_chunks
        from ai_agent.qdrant_store import reset_collection, store_chunks
        from app.cv_search import search_cv_documents

        storage = str(tmp_path / "qdrant_temp")
        reset_collection(storage)
        chunks = [
            {"chunk_id": "CV-0001-chunk-1", "candidate_id": "CV-0001", "source": "CV-0001.pdf",
             "text": "Python developer with FastAPI and SQL experience.", "section": "Experience"},
            {"chunk_id": "CV-0002-chunk-1", "candidate_id": "CV-0002", "source": "CV-0002.pdf",
             "text": "React frontend engineer with TypeScript.", "section": "Experience"},
        ]
        embedded = embed_chunks(chunks)
        store_chunks(embedded, storage_path=storage)

        results = search_cv_documents("python fastapi", ["CV-0001", "CV-0002"], storage_path=storage, limit=5)
        assert results
        assert results[0]["candidate_id"] == "CV-0001"
        assert "source" in results[0]
        assert results[0]["source"] == "CV-0001.pdf"
        assert "text" in results[0]

        # permission-filtered candidate_ids are respected by the adapter/retriever
        only_two = search_cv_documents("python", ["CV-0002"], storage_path=storage, limit=5)
        assert all(r["candidate_id"] == "CV-0002" for r in only_two)
    finally:
        # avoid leaking path mutation
        if str(repo_root) in sys.path:
            sys.path.remove(str(repo_root))
