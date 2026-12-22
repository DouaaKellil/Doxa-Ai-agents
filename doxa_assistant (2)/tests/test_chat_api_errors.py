from fastapi.testclient import TestClient

from app.chat_api import create_app
from app.http_backend import HttpBackendError


class FakeBackend:
    def __init__(self, me_payload=None, me_exc=None):
        self._me = me_payload or {"id": 7, "email": "n@example.com", "roles": ["manager", "hr"]}
        self.me_exc = me_exc

    def me(self):
        if self.me_exc:
            raise self.me_exc
        return self._me


class FakeService:
    def __init__(self, result=None):
        self.result = result or {"type": "message", "text": "ok"}
        self.history = {}
        self.audit = type("A", (), {"events": []})()
        self.pending = {}

    def handle_message(self, user, message):
        return self.result

    def confirm(self, user, pending_id):
        if pending_id == "expired":
            return {"type": "error", "code": "expired", "text": "That action expired. Please ask again."}
        if pending_id == "backend409":
            return {"type": "error", "code": "http_409:conflict", "text": "The change failed: http_409:{'token':'secret'}"}
        return {"type": "done", "ok": True}

    def cancel(self, user, pending_id):
        if pending_id == "expired":
            return {"type": "error", "code": "expired", "text": "That action expired. Please ask again."}
        return {"type": "cancelled", "cancelled": pending_id}


def auth():
    return {"Authorization": "Bearer tok"}


def make_client(*, me_exc=None, service=None):
    backend = FakeBackend(me_exc=me_exc)
    svc = service or FakeService()
    app = create_app(backend_factory=lambda token: backend, service_factory=lambda backend: svc)
    return TestClient(app)


def test_cancel_expired_returns_410():
    client = make_client()
    client.post("/chat", json={"message": "hi", "role": "manager"}, headers=auth())
    r = client.post("/cancel", json={"pending_id": "expired"}, headers=auth())
    assert r.status_code == 410
    assert r.json()["detail"] == "That action expired. Please ask again."


def test_backend_401_maps_to_401():
    client = make_client(me_exc=HttpBackendError(401, {"detail": "bad token", "access_token": "SECRET"}))
    r = client.post("/chat", json={"message": "hi", "role": "manager"}, headers=auth())
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid or expired token."
    assert "bad token" not in str(r.json())
    assert "access_token" not in str(r.json())


def test_backend_403_maps_to_403():
    client = make_client(me_exc=HttpBackendError(403, "forbidden"))
    r = client.post("/chat", json={"message": "hi", "role": "manager"}, headers=auth())
    assert r.status_code == 403
    assert r.json()["detail"] == "Access denied."


def test_backend_409_maps_to_409():
    svc = FakeService(result={"type": "error", "code": "http_409:conflict", "text": "The change failed: http_409:raw backend"})
    client = make_client(service=svc)
    client.post("/chat", json={"message": "hi", "role": "manager"}, headers=auth())
    r = client.post("/chat", json={"message": "do thing", "role": "manager"}, headers=auth())
    assert r.status_code == 409
    assert r.json()["detail"] == "Conflict."
    assert "raw backend" not in str(r.json())


def test_backend_422_maps_to_422():
    svc = FakeService(result={"type": "error", "code": "http_422:bad", "text": "The change failed: http_422:{'password':'x'}"})
    client = make_client(service=svc)
    client.post("/chat", json={"message": "hi", "role": "manager"}, headers=auth())
    r = client.post("/chat", json={"message": "do thing", "role": "manager"}, headers=auth())
    assert r.status_code == 422
    assert "password" not in str(r.json())


def test_backend_423_maps_to_423():
    client = make_client(me_exc=HttpBackendError(423, "locked"))
    r = client.post("/chat", json={"message": "hi", "role": "manager"}, headers=auth())
    assert r.status_code == 423
    assert "locked" in r.json()["detail"].lower()
