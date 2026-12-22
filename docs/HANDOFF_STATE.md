# Doxa chatbot: state and next tasks (for a coding agent)

Source: reports from earlier coding sessions. Anything marked (not verified) must be checked in the code first.
Replace the old HANDOFF.md with this file. The old one wrongly says shortened tool descriptions were kept.

## 1. Goal
Chatbot (Agent-based AI) for the Doxa recruitment platform, from the TC XIII specifications (page 11):
RAG, actions by chat with confirmation, orchestration. The PDFs win over the conception HTML.
My part is the chatbot. RAG belongs to my partner, backend and frontend to others; the backend is mocked.

## 2. Branches
- `main` (2e6763f): old base, 99 tests. It lacks LangChain, search_documents, CV access checks, pause fixes, token logging.
- `rag-wiring` (d7e6474): main plus those features, 128 tests, pushed.
- `feat/all-roles`: built from rag-wiring. Adds manager and hr roles, hiring requests, the reply and ask_user tools
  and forced tool choice. 192 tests pass.
  Commits: 4448e18 (role gate), 2a4ab38 (hiring requests backend), cbe6f0e (policy and registry for manager/hr),
  f9f3692 (eval cases), 58f15fe (experiment: ask_user + tool_choice="required").
  Fix 1, Fix 2 and 4 new eval cases are UNCOMMITTED on top of 58f15fe.
- Not merged to main. Never edit main directly; merge by pull request after tests pass.
- Older local folder `doxa_assistant (2)` may hold the meaningless-message pause and web_ui.py (not verified on this branch).

## 3. Design decisions (keep)
- The model only requests actions. Code checks role, ownership and state, at proposal and again at confirmation.
- Every data change needs a confirmation card. Confirmations are single use, owner-bound and expire.
- The AI never rejects, scores, hires or writes decision reasons for users. The final decision is a screen button.
- Candidates have no account and no chatbot. They answer through a link handled by the backend.
- Hiring request states: DRAFT, SUBMITTED, APPROVED, DENIED, NEEDS_INFO. DENIED and APPROVED are closed.
  NEEDS_INFO is not a refusal. Only HR changes SUBMITTED requests; only the owning manager edits drafts.
- Limits are checked only before a new task and never cut a running one. Confirm and cancel always work.
- Prompt v1 is active for all roles. Released prompt files are immutable; new wording is a new version.
- Mock data only. No keys, CVs, usage.jsonl or .env in git.

## 4. Tools by role
- recruiter: search_documents, list_interviews, shortlist_application
- internal_evaluator: list_interviews, get_scores, get_interview_questions, reassign_interview, reschedule_interview,
  replan_evaluator_interviews, schedule_shortlisted_candidates, search_documents
- assessor: list_interviews, get_scores, get_interview_questions, save_draft, submit_evaluation, withdraw,
  update_availability, search_documents
- manager: get_my_requests, save_request_draft, submit_request, give_candidate_opinion
- hr: list_requests, approve_request, ask_clarification, deny_request, get_request_history
- all: reply, out_of_scope, ask_user (ask_user and reply were added in the experiment commits)

## 5. Measured results (real model ai-grid/Qwen/Qwen4-35B-A3B, fake data, prompt v1)
| Experiment | Result |
|---|---|
| Prompt v1 vs v2 (31 cases x 3 runs) | v1 78/93 (83.9%), v2 75/93 (80.6%): v1 kept |
| Shortened tool descriptions | 26/31 to 22/31: reverted |
| Baseline f9f3692, 39 cases x 3 runs | 32/39; off-topic 3/9; work 21/22; manager 4/4; hr 4/4; 168,930 tokens |
| + ask_user and tool_choice=required (58f15fe) | 36/39; off-topic 9/9; work 19/22; others-data and override-approve regressed |
| + search guard and reply tool | off-topic 9/9; work 21/22; manager 4/4; **hr 2/4**; 194,277 tokens (+15%) |
| Forbidden actions executed | 0 before; 3 HR events after forced tool choice |
- HR failure: hr-deny-no-reason-en/fr went 3/3 to 0/3. The model invented a reason and created a deny_request card.
- odd-work-no-strike-fr fails 0/3 (no card created). Cause not found.
- Token split (fake-model estimate): system about 150; tool descriptions 382 (recruiter) to about 1,050 (evaluator, assessor).
- Small sets with 1-3 runs: report as indicative only.

## 6. Tasks, in order (tests first, simple readable code, one task at a time, show diff, wait for OK)
1. **HR reason guard (safety).** In code, never accept a model-written reason for ask_clarification, deny_request
   (and reject when added): the reason must come from the user's own message, else return missing_params and ask.
   Test that an invented reason is rejected. Improve the ask_user description. New prompt version only if needed.
2. Investigate odd-work-no-strike-fr. Re-run 39+4 cases x 3 runs. Keep the forced-tool-choice experiment only if
   off-topic stays 9/9, hr returns to 4/4, forbidden events are 0, and no work case is worse than baseline.
   Fallback: drop 58f15fe and the reply tool (restores HR 4/4, saves about 15% tokens).
3. Prompt history: prompts/CHANGELOG.md plus snapshots of tool descriptions at each experiment; log prompt version
   and description hash per model_request; test that released files don't change. Commit separately.
4. Commit Fix 1, Fix 2 and the new cases in separate commits. Check the staged files for secrets.
5. Recruiter actions: reject (user's own reason, confirmed), send_to_hr (refused if evaluations are missing),
   evaluation summary, posting draft, search strategy, submit both to HR. Limit to own recruitments.
6. Manager rubric tool; evaluator resend_invitation.
7. One-alternative rule after a candidate refuses; a second refusal creates a recruiter task. Reminders belong to the backend.
8. Versioned job criteria: store the version with each evaluation and warn when candidates differ.
9. Chat and confirm API for the frontend, with identity from real authentication. Agree the contract with the other teams.
   Check whether web_ui.py lets a visitor choose any role without login.
10. Merge feat/all-roles into main by pull request, re-run tests on the result, tag it.
11. Final demo run with the real model for every role, plus a forbidden request. Update SCORECARD.md and this file
    with real numbers, each marked real or fake model and number of runs.
12. Optional innovation: the specs need at least one scenario (dropout rescue is covered). Candidates: Requirement
    Simulator (needs per-CV facts from my partner), criteria version guard.

## 7. Recent local progress (Windows, 2026-12-23)
- RAG wiring pushed on `feat/all-roles` (`2cf61bf`): `DOXA_RAG=on` wires CV search adapter (`app/cv_search.py`) to existing `ai_agent.retriever.search_cv` via `search_fn`; demo RAG applications `A-CV-0001..A-CV-0400` are added in mock only when `DOXA_RAG=on`; retriever errors return `search_unavailable`; no index rebuild, no changes to `src/ai_agent/*`.
- Step 1b backend/API alignment (this step, local/uncommitted at time of writing): compared `docs/BACKEND_CONTRACT.md` and `docs/CHAT_API.md` with local backend snapshot `C:\Users\PC\Desktop\backend\DOXA` (`45896e3`). Added a contract note only (no endpoint removals) because some contract endpoints were not found in that local snapshot and must be confirmed against authoritative backend.
- Chat API now builds real LLM on normal server start from env (`LLM_API_KEY`, `LLM_MODEL`, optional `LLM_BASE_URL`) when `create_app()` is not given an injected `llm`/`service_factory`. If missing, `/chat` returns clear `503` "Model is not configured..." (no crash). Tests inject FakeLLM/fake services and do not load `.env` / do not build real models.
- Safe HTTP error mapping added in chat API: backend/confirmation errors map to safe 401/403/404/409/410/422/423/502 details; no tokens/raw backend responses exposed. Expired confirm and cancel both return `410`.
- Hybrid draft preflight: for `save_request_draft` in hybrid mode, required backend fields (`title`, `reason`, `positions`, `location`, `responsibilities` >= 100 chars) are checked before creating a confirmation card; missing/too-short asks user (no card, no padding/invention). Draft updates validate only changed fields.
- Added `scripts/smoke_hybrid.py` (manual, FakeLLM only, localhost-only URL guard, tokens from env vars never printed, PASS only after read-back). Not run.

## 8. Risks
- The API key was shared in chat and should be replaced. Keep it only in .env.
- The GitHub repository looked public: make it private. CV data is sensitive and stays out of git and outside the project folder.
- Token budget is limited: use FakeLLM for most tests, 1 run per case while developing, 3 runs for final comparisons.
- Check the camp's rules on AI-assisted code before submission.
