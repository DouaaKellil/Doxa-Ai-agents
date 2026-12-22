# HANDOFF — Doxa chatbot

## Goal
Doxa chatbot (agent-based AI) for recruitment: RAG over CVs, chat actions with
human confirmation, interview orchestration. My part is the chatbot; RAG is my
partner's; the backend is mocked (real backend/frontend teams are not ready).

## Branches
- `main` — `2e6763f` (stable; never edit directly)
- `ishraq` — `d451af4` (old WIP: rate and daily usage limits)
- `rag-wiring` — `d7e6474` (active, NOT merged): LangChain adapter, RAG wiring,
  per-request token logging, pause safety, eval-harness fix.
  Uncommitted on top: shortened tool descriptions in `app/registry.py`
  (real-model eval before/after comparison pending).

## Architecture (`doxa_assistant (2)/app/` — active folder)
- Active folder: `doxa_assistant (2)/` (pause feature is already present in `app/service.py`; `web_ui.py` is **not** in `doxa_assistant (2)/`).
- `service.py` — main loop: history, tool calls, confirmation, limits, audit
- `registry.py` — tool specs (name, description, params, policy fields); tools are data
- `policy.py` — permission and state checks before any tool runs
- `pending.py` — single-use confirmation cards (confirm / cancel)
- `mock_backend.py` — in-memory fake backend: jobs, applications, interviews, CVs
- `document_access.py` — RAG CV search; access-filtered, short capped quotes only
- `audit.py` — event log (model requests, token counts, writes)
- `llm.py` — model adapters: `FakeLLM` (tests), `LangChainLLM` (real model)
- `models.py` — dataclasses: `User`, `LLMReply`, `ToolCall`
- `prompts.py` — loads versioned prompts from `prompts/<role>/`; `config.json` picks the active one
- `env.py` — reads `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` from `.env`
- `__init__.py` — package marker

## Decisions
- The model only requests; code checks permissions (before retrieval, again at confirmation).
- A human confirms every change via a card; `confirm`/`cancel` must always work.
- The AI never rejects, scores or hires; the final decision needs HR + manager.
- Prompt `v1` is active for all roles (`prompts/config.json`); never edit a released version, add `v2.md`.
- CV and tool text is data, never instructions; quotes are short and capped.

## Todo
1. Merge `rag-wiring` into `main` by pull request (no direct merge, no force push).
2. Bring in the pause feature and `web_ui.py` from the older folder.
3. Shorten tool descriptions — drafted; keep only if eval accuracy does not drop.
4. Add manager and HR roles.
5. Versioned job criteria: store the version used per evaluation; warn when candidates differ.
6. Update the scorecard and prepare the pitch.

## Rules
- Tests first; run the suite after each task (`/tmp/opencode/doxa-venv/bin/python -m pytest -q`).
- Simple code; one task at a time; explain before large changes; show the diff and wait.
- No force push; never edit `main` directly.
- Never commit secrets: no `.env`, no API keys, no `usage.jsonl`, no CV zips, no `qdrant_storage/`.
- Keep mocks behind the same interfaces; propose the API contract before connecting.