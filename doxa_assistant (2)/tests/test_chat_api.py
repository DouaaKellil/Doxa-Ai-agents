import pytest
from fastapi.testclient import TestClient

from app.chat_api import create_app


class FakeBackend:
    def __init__(self, me_payload):
        self._me = me_payload
        self.calls = []

    def me(self):
        self.calls.append("me")
        return self._me


class FakeService:
    def __init__(self):
        self.history = {}
        self.audit = type("A", (), {"events": []})()
        self.pending = {}

    def handle_message(self, user, message):
        self.last = (user.id, user.role, message)
        return {
            "type": "confirm",
            "text": "",
            "cards": [{"pending_id": "p1", "summary": "Do thing", "risk": "internal"}],
        }

    def confirm(self, user, pending_id):
        if pending_id == "expired":
            return {"type": "error", "code": "expired", "text": "That action expired. Please ask again."}
        return {"type": "done", "ok": True, "pending_id": pending_id}

    def cancel(self, user, pending_id):
        if pending_id == "expired":
            return {"type": "error", "code": "expired", "text": "That action expired. Please ask again."}
        if pending_id == "missing":
            return {"type": "error", "code": "not_found", "text": "That action was not found."}
        return {"type": "cancelled", "cancelled": pending_id}


def make_client(me_payload=None, service=None):
    me_payload = me_payload or {"id": 7, "email": "n@example.com", "roles": ["manager", "hr"]}
    backend = FakeBackend(me_payload)
    svc = service or FakeService()
    app = create_app(backend_factory=lambda token: backend, service_factory=lambda backend: svc)
    return TestClient(app), backend, svc


def auth(token="tok"):
    return {"Authorization": f"Bearer {token}"}


def test_health():
    client, _, _ = make_client()
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_chat_requires_bearer_token():
    client, _, _ = make_client()
    r = client.post("/chat", json={"message": "hi", "role": "manager"})
    assert r.status_code == 401


def test_chat_rejects_role_not_in_me_roles():
    client, _, _ = make_client()
    r = client.post("/chat", json={"message": "hi", "role": "recruiter"}, headers=auth())
    assert r.status_code == 403


def test_chat_accepts_role_from_me_and_returns_cards():
    client, backend, svc = make_client()
    r = client.post("/chat", json={"message": "hello", "role": "manager"}, headers=auth())
    assert r.status_code == 200
    body = r.json()
    assert body["type"] == "confirm"
    assert body["cards"][0]["pending_id"] == "p1"
    assert svc.last == ("7", "manager", "hello")
    assert "me" in backend.calls


def test_confirm_and_cancel_return_json():
    client, _, _ = make_client()
    # establish session/state first
    r = client.post("/chat", json={"message": "hi", "role": "manager"}, headers=auth())
    assert r.status_code == 200
    r = client.post("/confirm", json={"pending_id": "p1"}, headers=auth())
    assert r.status_code == 200
    assert r.json()["ok"] is True
    r = client.post("/cancel", json={"pending_id": "p1"}, headers=auth())
    assert r.status_code == 200
    assert r.json()["cancelled"] == "p1"


def test_expired_confirmation_returns_clear_error():
    client, _, _ = make_client()
    # establish session
    client.post("/chat", json={"message": "hi", "role": "manager"}, headers=auth())
    r = client.post("/confirm", json={"pending_id": "expired"}, headers=auth())
    assert r.status_code == 410
    assert "expired" in r.json()["detail"].lower()


def test_expired_cancel_returns_clear_error():
    client, _, _ = make_client()
    client.post("/chat", json={"message": "hi", "role": "manager"}, headers=auth())
    r = client.post("/cancel", json={"pending_id": "expired"}, headers=auth())
    assert r.status_code == 410
    assert "expired" in r.json()["detail"].lower()
