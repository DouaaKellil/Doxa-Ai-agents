"""Small FastAPI chat API for the assistant.

Bearer token identifies the user via /api/auth/me. Token is never logged or stored
in history/audit.
"""

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel

import os

from .access import AccessDenied, authorize_chat_role
from .backend_factory import build_backend
from .env import load_env
from .http_backend import HttpBackendError
from .llm import LangChainLLM
from .mock_backend import BackendError
from .models import User
from .service import AssistantService


def _default_search_fn():
    if os.environ.get("DOXA_RAG") != "on":
        return None
    from .cv_search import search_cv_documents
    return search_cv_documents


def build_llm_from_env(source=None):
    source = source or os.environ
    api_key = (source.get("LLM_API_KEY") or "").strip()
    model = (source.get("LLM_MODEL") or "").strip()
    if not api_key or not model:
        return None
    base_url = (source.get("LLM_BASE_URL") or "").strip() or None
    return LangChainLLM(model, base_url, api_key)


_SAFE_ERROR_DETAILS = {
    400: "Bad request.",
    401: "Invalid or expired token.",
    403: "Access denied.",
    404: "Not found.",
    409: "Conflict.",
    410: "That action expired. Please ask again.",
    422: "Invalid request.",
    423: "Locked.",
}


def _safe_http_error(exc: HttpBackendError):
    status = int(getattr(exc, "status_code", 500) or 500)
    detail = _SAFE_ERROR_DETAILS.get(status, "Backend error.")
    return status, detail


def _result_error_http(result):
    code = str((result or {}).get("code") or "")
    text = str((result or {}).get("text") or "")
    if code == "expired":
        return 410, _SAFE_ERROR_DETAILS[410]
    if code == "not_found":
        return 404, _SAFE_ERROR_DETAILS[404]
    if code == "already_used":
        return 409, "Already used."
    for status in (401, 403, 404, 409, 422, 423):
        if code.startswith(f"http_{status}") or f" {status}" in code:
            return status, _SAFE_ERROR_DETAILS[status]
    if "401" in text and "http" in code:
        return 401, _SAFE_ERROR_DETAILS[401]
    return 400, "Invalid request."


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
    auto_llm = llm is None and service_factory is None
    if auto_llm:
        load_env()
    backend_factory = backend_factory or (lambda token: build_backend(token=token))
    if search_fn is None:
        search_fn = _default_search_fn()
    if auto_llm:
        llm = build_llm_from_env()
    app = FastAPI()
    states = {}  # user_id -> {"service": AssistantService, "role": str}

    def _service_for(token: str):
        try:
            backend = backend_factory(token)
        except Exception:
            raise HTTPException(status_code=500, detail="Backend configuration error")
        try:
            me = backend.me()
        except HttpBackendError as e:
            status, detail = _safe_http_error(e)
            raise HTTPException(status_code=status, detail=detail)
        except BackendError:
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
        if getattr(svc, "llm", "SENTINEL") is None:
            raise HTTPException(status_code=503, detail="Model is not configured. Set LLM_API_KEY and LLM_MODEL.")
        try:
            result = svc.handle_message(user, body.message)
        except HttpBackendError as e:
            status, detail = _safe_http_error(e)
            raise HTTPException(status_code=status, detail=detail)
        except BackendError:
            raise HTTPException(status_code=502, detail="Backend error")
        if isinstance(result, dict) and result.get("type") == "error":
            code = str(result.get("code") or "")
            if code.startswith("http_") or code in {"expired", "not_found", "already_used"}:
                status, detail = _result_error_http(result)
                raise HTTPException(status_code=status, detail=detail)
            if code == "model_not_configured":
                raise HTTPException(status_code=503, detail="Model is not configured. Set LLM_API_KEY and LLM_MODEL.")
            # never expose raw backend/token-bearing details
            safe = {"type": "error", "code": "error", "text": "Request could not be completed."}
            return safe
        return result

    def _confirm_like(body: ConfirmIn, authorization: str | None, action: str):
        svc, user = _get_state(authorization, None)
        try:
            result = svc.confirm(user, body.pending_id) if action == "confirm" else svc.cancel(user, body.pending_id)
        except HttpBackendError as e:
            status, detail = _safe_http_error(e)
            raise HTTPException(status_code=status, detail=detail)
        except BackendError:
            raise HTTPException(status_code=502, detail="Backend error")
        if result.get("type") == "error":
            status, detail = _result_error_http(result)
            raise HTTPException(status_code=status, detail=detail)
        return result

    @app.post("/confirm")
    def confirm(body: ConfirmIn, authorization: str | None = Header(default=None)):
        return _confirm_like(body, authorization, "confirm")

    @app.post("/cancel")
    def cancel(body: ConfirmIn, authorization: str | None = Header(default=None)):
        return _confirm_like(body, authorization, "cancel")

    return app
