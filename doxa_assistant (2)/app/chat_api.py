"""Small FastAPI chat API for the assistant.

Bearer token identifies the user via /api/auth/me. Token is never logged or stored
in history/audit.
"""

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

import os

from .access import AccessDenied, authorize_chat_role
from .backend_factory import build_backend
from .mock_backend import BackendError
from .models import User
from .service import AssistantService


def _default_search_fn():
    if os.environ.get("DOXA_RAG") != "on":
        return None
    from .cv_search import search_cv_documents
    return search_cv_documents


class ChatIn(BaseModel):
    message: str
    role: str | None = None


class ConfirmIn(BaseModel):
    pending_id: str


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Missing bearer token")
    return token


def create_app(backend_factory=None, service_factory=None, llm=None, search_fn=None):
    backend_factory = backend_factory or (lambda token: build_backend(token=token))
    if search_fn is None:
        search_fn = _default_search_fn()
    app = FastAPI()
    states = {}  # user_id -> {"service": AssistantService, "role": str}

    def _service_for(token: str):
        try:
            backend = backend_factory(token)
        except Exception:
            raise HTTPException(status_code=500, detail="Backend configuration error")
        try:
            me = backend.me()
        except BackendError as e:
            if "401" in str(e):
                raise HTTPException(status_code=401, detail="Invalid or expired token")
            raise HTTPException(status_code=502, detail="Backend error")
        return backend, me

    def _get_state(authorization: str | None, requested_role: str | None, *, require_role: bool = True):
        token = _bearer(authorization)
        backend, me = _service_for(token)
        user_id = str(me.get("id"))
        role = requested_role or (states.get(user_id) or {}).get("role")
        if not role:
            roles = me.get("roles") or []
            if len(roles) == 1:
                role = roles[0]
            elif require_role:
                raise HTTPException(status_code=400, detail="role is required")
            else:
                raise HTTPException(status_code=400, detail="role is required")
        try:
            auth = authorize_chat_role(type("B", (), {"me": lambda self=None: me})(), role)
        except AccessDenied:
            raise HTTPException(status_code=403, detail="Role not allowed for this user")
        if user_id not in states:
            if service_factory is not None:
                svc = service_factory(backend)
            else:
                svc = AssistantService(llm=llm, backend=backend, search_fn=search_fn)
            states[user_id] = {"service": svc, "role": auth["active_role"]}
        else:
            states[user_id]["role"] = auth["active_role"]
            states[user_id]["service"].backend = backend
        return states[user_id]["service"], User(user_id, states[user_id]["role"])

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/chat")
    def chat(body: ChatIn, authorization: str | None = Header(default=None)):
        svc, user = _get_state(authorization, body.role)
        return svc.handle_message(user, body.message)

    def _confirm_like(body: ConfirmIn, authorization: str | None, action: str):
        svc, user = _get_state(authorization, None)
        result = svc.confirm(user, body.pending_id) if action == "confirm" else svc.cancel(user, body.pending_id)
        if result.get("type") == "error":
            code = result.get("code")
            if code == "expired":
                raise HTTPException(status_code=410, detail=result.get("text", "Confirmation expired"))
            if code == "not_found":
                raise HTTPException(status_code=404, detail=result.get("text", "Not found"))
            if code == "already_used":
                raise HTTPException(status_code=409, detail=result.get("text", "Already used"))
            raise HTTPException(status_code=400, detail=result.get("text", "Invalid confirmation"))
        return result

    @app.post("/confirm")
    def confirm(body: ConfirmIn, authorization: str | None = Header(default=None)):
        return _confirm_like(body, authorization, "confirm")

    @app.post("/cancel")
    def cancel(body: ConfirmIn, authorization: str | None = Header(default=None)):
        return _confirm_like(body, authorization, "cancel")

    return app
