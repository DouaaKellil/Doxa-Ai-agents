# Chat API (FastAPI)

Small HTTP wrapper over `AssistantService` (`doxa_assistant (2)/app/chat_api.py`).

## Endpoints

- `GET /health` → `200 {"status":"ok"}`
- `POST /chat` body `{"message": "...", "role": "manager"}` → assistant response JSON (includes `cards` with `pending_id/summary/risk/details` when confirmation is required)
- `POST /confirm` body `{"pending_id":"..."}` → confirmation result JSON
- `POST /cancel` body `{"pending_id":"..."}` → cancellation result JSON

## Auth / role

- Every `/chat|/confirm|/cancel` call requires `Authorization: Bearer <token>`.
- The bearer token identifies the user via backend `GET /api/auth/me` (never called with a real backend in tests; tests mock the backend).
- The requested `role` (or stored active role for confirm/cancel) must be present in `/api/auth/me.roles`; otherwise `403`.
- Missing/invalid token → `401`. Role not allowed → `403`. Expired confirmation → `410` (clear detail). Not found/already used confirmations return clear 404/409 errors.

## State / safety

- One `AssistantService` state is kept per user id (in memory).
- The bearer token is used only to identify the user and build the backend; it is **never** logged and **never** stored in chat history or the audit log.
- Backend selection: `DOXA_BACKEND=mock` (default) or `DOXA_BACKEND=http` with `DOXA_BACKEND_URL` (see `docs/BACKEND_CONTRACT.md`). In hybrid mode, mock-only-id tools are hidden/blocked.

## Run (local)

```bash
cd "doxa_assistant (2)"
uvicorn app.chat_api:app --factory  # or wrap create_app() in a small ASGI entrypoint
```

(For production wiring, construct with a real LLM and env-selected backend factory; tests use `create_app(backend_factory=..., service_factory=...)` with mocked HTTP only.)
