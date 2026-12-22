# Chat API (FastAPI)

Small HTTP wrapper over `AssistantService` (`doxa_assistant (2)/app/chat_api.py`).

## Endpoints

- `GET /health` -> `200 {"status":"ok"}`
- `POST /chat` body `{"message": "...", "role": "manager"}` -> assistant response JSON (includes `cards` with `pending_id/summary/risk/details` when confirmation is required)
- `POST /confirm` body `{"pending_id":"..."}` -> confirmation result JSON
- `POST /cancel` body `{"pending_id":"..."}` -> cancellation result JSON

## Auth / role

- Every `/chat|/confirm|/cancel` call requires `Authorization: Bearer <token>`.
- The bearer token identifies the user via backend `GET /api/auth/me` (never called with a real backend in tests; tests mock the backend).
- The requested `role` (or stored active role for confirm/cancel) must be present in `/api/auth/me.roles`; otherwise `403`.
- Missing bearer token -> `401`. Invalid/expired backend token -> `401`. Role not allowed -> `403`.

## Confirmation / error codes

- Expired confirmation (`confirm` or `cancel`) -> `410` with safe detail.
- Pending action not found -> `404`.
- Pending action already used -> `409`.
- Backend-mapped errors return safe HTTP statuses/details (no tokens/raw backend responses): `401`, `403`, `404`, `409`, `422`, `423`; other backend failures -> `502`/safe backend error.
- If the LLM is not configured for normal server startup, `/chat` returns `503` with `{"detail":"Model is not configured. Set LLM_API_KEY and LLM_MODEL."}` (no crash).

## State / safety

- One `AssistantService` state is kept per user id (in memory).
- The bearer token is used only to identify the user and build the backend; it is **never** logged and **never** stored in chat history or the audit log.
- Backend selection: `DOXA_BACKEND=mock` (default) or `DOXA_BACKEND=http` with `DOXA_BACKEND_URL` (see `docs/BACKEND_CONTRACT.md`). In hybrid mode, mock-only-id tools are hidden/blocked.

## LLM wiring (normal server start)

- On normal `create_app()` startup (when no `llm`/`service_factory` is injected), the app loads env (`.env` via `load_env()`) and builds the real LLM from env:
  - `LLM_API_KEY` (required)
  - `LLM_MODEL` (required)
  - `LLM_BASE_URL` (optional, OpenAI-compatible base URL)
- If `LLM_API_KEY` or `LLM_MODEL` is missing, the server still starts but `/chat` returns a clear `503` "model not configured" error.
- Tests inject fake services/LLMs and do not require real keys or real model calls.

## Run (local)

```bash
cd "doxa_assistant (2)"
uvicorn app.chat_api:app --factory  # or wrap create_app() in a small ASGI entrypoint
```

For local wiring, set `DOXA_BACKEND`/`DOXA_BACKEND_URL` and `LLM_*` as needed; never print secrets.
