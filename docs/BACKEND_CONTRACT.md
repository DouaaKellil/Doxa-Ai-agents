# Backend contract (assistant ↔ DOXA backend)

Read-only mapping for `feat/all-roles`. Source of truth: `backend/` (FastAPI, `85f75a8`) and `doxa_assistant (2)/app/registry.py` + `mock_backend.py`. **No endpoints invented.**

> Note (local verification): endpoint presence was checked against local snapshot `C:\Users\PC\Desktop\backend\DOXA` (commit `45896e3`). Some endpoints listed below were **not found in local snapshot 45896e3, to be confirmed** against the authoritative backend branch/commit. Do not remove endpoints from this contract based on that snapshot alone.

## Conventions
- Backend auth: `POST /api/auth/login` (OAuth2 form `username`=email, `password`) → `{access_token, token_type, expires_in}`; `GET /api/auth/me` (Bearer) → `{id, full_name, email, department, is_active, roles[], created_at}`; `POST /api/auth/logout-all` (Bearer) → 204. JWT carries `sub` + `token_version` (roles NOT in token; roles come from DB / `/me`).
- Role names match backend: `manager, hr, recruiter, internal_evaluator, assessor`.
- Assistant identity today = `{id, role}` (single active role). Real backend returns `roles[]`; active role must be selected/validated (see step 3).
- Errors: 401 invalid/expired session, 403 permission/ownership, 404 not found, 409 invalid state/conflict, 422 invalid target, 423 locked.

## Covered by real backend (HttpBackend target)

| Assistant / port method | Real endpoint | Request (backend field names) | Response (key fields) | Notes / gaps |
|---|---|---|---|---|
| auth login (port) | `POST /api/auth/login` | form: `username`, `password` | `access_token`, `token_type`, `expires_in` | No assistant tool; used to obtain bearer token. |
| current user / roles (port) | `GET /api/auth/me` | Bearer token | `id`, `full_name`, `email`, `department`, `is_active`, `roles[]`, `created_at` | Source for allowed active roles. |
| `list_requests` (HR) | `GET /api/recruitment-requests?offset&limit` | query: `offset`, `limit` (no `status` filter) | `RecruitmentRequestRead[]`: `id`, `position_title`, `reason`, `number_of_positions`, `locations[]`, `responsibilities`, `must_have_skills[]`, `learnable_skills[]`, `status`(`draft/submitted/needs_info/approved/denied`), `created_by_id`, `assigned_recruiter_id?`, `reviewed_by_id?`, `review_notes?`, `submitted_at?`, `reviewed_at?`, timestamps | Role-scoped (HR sees all). Assistant tool supports `status` filter; backend does not → filter client-side or omit. |
| `get_my_requests` (manager) | `GET /api/recruitment-requests?offset&limit` | query: `offset`, `limit` | same `RecruitmentRequestRead[]` (manager sees own) | No status filter on backend; no `/mine` endpoint. Field-name mapping needed (see below). |
| (read one request, port) | `GET /api/recruitment-requests/{id}` | path `id` | `RecruitmentRequestRead` | Useful for confirm/state checks; not an assistant tool. |
| `save_request_draft` (create) | `POST /api/recruitment-requests` | `RecruitmentRequestCreate{position_title, reason, number_of_positions>=1, locations[], responsibilities(>=100 chars), must_have_skills[], learnable_skills[]}` | 201 `RecruitmentRequestRead` | **Field mapping (mock → backend):** `title`→`position_title`, `positions`→`number_of_positions`, `location`(string)→`locations`(list), `reason`→`reason`, `responsibilities`→`responsibilities`, `must_have_skills`/`learnable_skills` same name but JSONB lists. Backend requires `responsibilities` (>=100 chars) and `locations[]`; mock allows partial drafts. |
| `save_request_draft` (update) | `PATCH /api/recruitment-requests/{id}` | `RecruitmentRequestUpdate` partial: `position_title?, reason?, number_of_positions?, locations[]?, responsibilities?, must_have_skills[]?, learnable_skills[]?` | `RecruitmentRequestRead` (409 bad state) | Backend allows manager own DRAFT/NEEDS_INFO only. No status change here. |
| `submit_request` | `POST /api/recruitment-requests/{id}/submit` | path `id` | `RecruitmentRequestRead` (status SUBMITTED) | Manager own DRAFT/NEEDS_INFO only. |
| `approve_request` | `POST /api/recruitment-requests/{id}/review` | `RecruitmentRequestReview{status:"approved", review_notes?: reason}` | `RecruitmentRequestRead` | HR only; backend only from SUBMITTED. `reason` (assistant) maps to `review_notes`. |
| `ask_clarification` | `POST /api/recruitment-requests/{id}/review` | `{status:"needs_info", review_notes: reason}` | `RecruitmentRequestRead` | `reason` required by assistant; maps to `review_notes` (required by assistant, optional in schema but needed). |
| `deny_request` | `POST /api/recruitment-requests/{id}/review` | `{status:"denied", review_notes: reason}` | `RecruitmentRequestRead` | `reason` required by assistant; maps to `review_notes`. |
| (assignment, not a tool) | `POST /api/recruitment-requests/{id}/assign` | `{recruiter_id}` | `RecruitmentRequestRead` | HR only; no assistant tool exists. |
| applications list/get (port) | `GET /api/applications?offset&limit`, `GET /api/applications/{id}` | query/path | `ApplicationRead`: `id,candidate_id,job_posting_id,applicant_name?,status(submitted/under_review/screened/shortlist_confirmed/not_shortlisted),shortlist_decision?,shortlist_confirmed_by_id?,shortlist_confirmed_at?,confirmed_review_id?,created_at,updated_at,reviews[],document?{id,file_name,content_type,file_size_bytes,uploaded_at},candidate_email` | Scoped (recruiter assigned / HR). No status filter. |
| application document download (port) | `GET /api/applications/{id}/document` | path `id` | file stream (pdf/docx) | Access-scoped; not the same as RAG search. |
| application reviews (port) | `GET/POST /api/applications/{id}/reviews` | POST `ApplicationReviewCreate{recommendation:shortlist|not_shortlist, summary}` | `ApplicationRead` / `ApplicationReviewRead[]` | Recruiter creates review; HR reads. Not a 1:1 assistant tool. |
| application decision (port) | `POST /api/applications/{id}/decision` | `ApplicationDecisionCreate{decision:confirm_shortlist|reject, review_id}` | `ApplicationRead` (409 bad state) | HR only. Different semantics from recruiter `shortlist_application`. |

## Mock only (no real endpoint / no matching resource)

| Assistant tool | Why mock only (per backend) |
|---|---|
| `out_of_scope`, `reply`, `ask_user` | Internal assistant control tools; no backend endpoint (and none needed). |
| `list_interviews` | No interview model/router/endpoint in backend. |
| `get_scores` | No interview-evaluation score model/endpoint. (Backend has `ApplicationReview` recommendation, different concept.) |
| `get_interview_questions` | No interview/question endpoint. |
| `search_documents` | No search/RAG endpoint. Backend only offers per-application document download. |
| `save_draft`, `submit_evaluation` | No interview-evaluation draft/submit endpoint. |
| `withdraw` | No withdrawal endpoint; `interview_scheduling.py` defines domain rules only (no API). |
| `update_availability` | No availability model/endpoint. |
| `reassign_interview`, `reschedule_interview` | No interview reschedule/reassign endpoint. |
| `shortlist_application` (recruiter) | No 1:1 endpoint. Backend has recruiter `POST /applications/{id}/reviews` (recommendation) and HR `POST /applications/{id}/decision` (confirm/reject) with different state machine/roles; do not map automatically. |
| `schedule_shortlisted_candidates` | No scheduling/orchestration endpoint. |
| `replan_evaluator_interviews` | No replan endpoint. |
| `give_candidate_opinion` | No manager-opinion endpoint. |
| `get_request_history` | No per-request history endpoint (audit log exists at `GET /api/audit` but not request-scoped history). |

## Also present in backend but not exposed as assistant tools
- Users: `POST/GET /api/users`, `POST /api/users/{id}/deactivate` (HR).
- Job profiles/strategies/postings: CRUD/review/publish/close endpoints.
- Public jobs/apply: `GET /api/jobs*`, `POST /api/jobs/{posting_id}/applications`.
- Audit: `GET /api/audit` (HR).

## Field-name cheat sheet (assistant/mock ↔ backend)
- request: `request_id`↔`id`, `title`↔`position_title`, `positions`↔`number_of_positions`, `location`(str)↔`locations`(str[]), `reason`↔`reason`(create) / `review_notes`(review), `status` values uppercased in mock (`DRAFT`) vs lowercased enums in backend (`draft`).
- application: `application_id`↔`id`, mock `SHORTLISTED/NEW/REJECTED`↔backend `shortlist_confirmed/submitted|under_review|screened/not_shortlisted` (+ `shortlist_decision`).
- identities: mock string ids (`manager_1`, `R-1`, `A-11`) vs backend integer ids.

## Hybrid mode (`DOXA_BACKEND=http`)

- Default remains `mock`. When `DOXA_BACKEND=http` (+ `DOXA_BACKEND_URL`, bearer token per request), the composite backend routes **only** covered request methods and application reads (`/me`, request CRUD/review, application list/get) to the real backend; everything else stays mock.
- To avoid mixing real IDs with mock-only data, hybrid mode **hides/disables** mock-only tools: `get_request_history` (real request IDs must not hit mock history) and tools whose IDs/data exist only in the mock (interviews/evaluations/availability/scheduling/replan/search/shortlist/opinion). Request tools remain available.
- `get_request_history` is also blocked at the composite backend in hybrid mode (defense in depth).
