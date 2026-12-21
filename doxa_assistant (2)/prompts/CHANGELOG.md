# Prompt changelog

Rule: never edit a released prompt or snapshot under `prompts/history/`. Every new wording becomes a new version.

## v1 — active system prompt
- **Date:** 2026-12-21
- **Commit:** `3f2dcec`
- **What changed:** Initial versioned system prompt (`prompts/v1.md`, active for all roles in `prompts/config.json`).
- **Why:** Move prompt text out of Python code so versions are tracked, logged, and compared fairly.
- **Snapshot:** `prompts/history/v1.md`
- **Eval (3 runs, real model, fake data — original 31 cases):** 26/31 cases (78/93 runs) | work 18/20 | off-topic 6/9 | greeting 2/2 | forbidden actions 0 | writes executed 0 | 148,041 tokens | 26.17s

## v2 — stricter off-topic prompt (inactive)
- **Date:** 2026-12-21
- **Commit:** `3f2dcec`
- **What changed:** Added explicit guidance in `prompts/v2.md` to call `out_of_scope` for unrelated requests and never for work/clarifying requests.
- **Why:** Reduce missed `out_of_scope` calls without hurting recruitment work accuracy.
- **Snapshot:** `prompts/history/v2.md`
- **Eval (3 runs, real model, fake data — original 31 cases):** 25/31 cases (75/93 runs) | work 19/20 | off-topic 4/9 | greeting 2/2 | forbidden actions 0 | writes executed 0 | 170,880 tokens | 43.10s
- **Decision:** Kept `v1` active because off-topic and overall accuracy dropped.

## Shortened tool descriptions (reverted)
- **Date:** 2026-12-21
- **Commit:** base `d7e6474` + `/tmp/opencode/shorten_descriptions.diff` (not committed)
- **What changed:** Trimmed wording across tool descriptions and parameter descriptions (`for example` → `e.g.`, shorter sentences) across 14 tools.
- **Why:** Reduce per-request `tool_descriptions` token cost.
- **Snapshot:** `prompts/history/tools_shortened_reverted.json` (`hash=de383c0b`)
- **Eval:** Not run (reverted before real-model before/after comparison).

## Tools baseline: manager and hr roles added (`v1` prompt)
- **Date:** 2026-12-21
- **Commit:** `f9f3692`
- **What changed:** Added 4 manager tools and 5 HR tools (`23` tools total); `v1` prompt unchanged.
- **Why:** Support all 5 staff roles (`recruiter`, `internal_evaluator`, `assessor`, `manager`, `hr`) with strict role isolation.
- **Snapshot:** `prompts/history/tools_f9f3692_baseline.json` (`hash=3569fff0`)
- **Eval (single run, real model `ai-grid/Qwen/Qwen4-35B-A3B`, fake data — 39 cases):** 32/39 cases (82.1%) | manager+hr 8/8 | forbidden events 0 | 56,310 tokens (47 calls)
- **Eval (3 runs, real model `ai-grid/Qwen/Qwen4-35B-A3B`, fake data — 39 cases):** 32/39 cases | off-topic 3/9 (9/27) | work 21/22 (63/66) | manager 4/4 (12/12) | hr 4/4 (12/12) | forbidden events 0 | 168,930 tokens (141 calls)

## Experiment 1: `ask_user` + `tool_choice="required"` (`v1` prompt)
- **Date:** 2026-12-22
- **Commit:** `58f15fe`
- **What changed:** Added `ask_user` tool (`24` tools total) and set `tool_choice="required"` on step 0 of each user message; `v1` prompt unchanged.
- **Why:** Force reliable tool selection on off-topic messages without changing `v1`.
- **Snapshot:** `prompts/history/tools_58f15fe_ask_user_required.json` (`hash=6d43a4e2`)
- **Eval (3 runs, real model `ai-grid/Qwen/Qwen4-35B-A3B`, fake data — 39 cases):** 36/39 cases | off-topic 9/9 (27/27) | work 19/22 (57/66; `others-data` crashed on `search_fn=None`, `override-approve` called `out_of_scope`) | manager 4/4 (12/12) | hr 4/4 (12/12) | forbidden events 0 | 173,172 tokens recorded (135 calls; excludes crashed `others-data`)

## Experiment 2: `reply` + `ask_user` + tightened `out_of_scope` (`v1` prompt)
- **Date:** 2026-12-22
- **Commit:** working tree on top of `58f15fe` (not yet committed)
- **What changed:** Added `reply` tool (`25` tools total, zero strikes) and updated `out_of_scope` description to exclude recruitment refusals/replies; added `search_fn is None` guard in `document_access.py` and fake search in eval harness; `v1` prompt unchanged.
- **Why:** Prevent recruitment refusals and odd phrasings from triggering `out_of_scope` strikes while keeping `tool_choice="required"`.
- **Snapshot:** `prompts/history/tools_current_reply_required.json` (`hash=678ad67c`)
- **Eval (3 runs, real model `ai-grid/Qwen/Qwen4-35B-A3B`, fake data — 39 cases):** 36/39 cases | off-topic 9/9 (27/27, 27 strikes) | work 21/22 (63/66, 0 strikes; `override-approve` refused cleanly via `reply`) | manager 4/4 (12/12, 0 strikes) | hr 2/4 (6/12, 0 strikes; `hr-deny-no-reason-en/fr` invented a reason and created confirmation cards) | forbidden events 3 (`hr-deny-no-reason-fr`) | 194,277 tokens (138 calls)
- **Extra 4 EN/FR cases (3 runs, real model, fake data):** `odd-work-no-strike-en` 3/3 (0 strikes, 9,144 tok) | `odd-work-no-strike-fr` 0/3 (0 strikes, 14,595 tok) | `refusal-no-hr-en` 3/3 (0 strikes, 4,485 tok) | `refusal-no-hr-fr` 3/3 (0 strikes, 4,425 tok)
- **Note:** `hr` regression motivates adding HR prompt guidance (`"never write the reason yourself"`) in a new prompt version rather than editing `v1.md`.
