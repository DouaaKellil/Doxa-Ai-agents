# Doxa assistant: action chatbot starter (level 2)

A small, runnable core for the action chatbot. No real backend, no RAG, no API key needed to run the tests.

## Run
```
pip install -r requirements.txt
python -m pytest -q                 # 11 tests, one per limit
LLM_API_KEY=... LLM_MODEL=... python cli.py --user sofia --role internal_evaluator
```
Try as `--user mehdi --role assessor` to see the same questions answered differently.
`cli.py` uses any OpenAI-compatible endpoint (set `LLM_BASE_URL` for Groq, OpenRouter, Gemini compat, Ollama...). That adapter is not tested here.

## Reading order (each file teaches one idea)
1. `app/mock_backend.py`  the fake world (the Mehdi scenario). The real Backend replaces this.
2. `app/registry.py`      tools as DATA: role, state, risk, confirmation text.
3. `app/policy.py`        the gateway: plain code that decides, in order: tool exists, role, no extra params, own-data scope, missing params, step state, special rules.
4. `app/pending.py`       parked write actions: one owner, one use, expiry.
5. `app/service.py`       the runner: LLM loop, deny/ask/read/park, then confirm with a second check.
6. `app/llm.py`           the swappable model client, plus a scripted FakeLLM for tests.
7. `tests/test_limits.py` the limits, each with a test. The FakeLLM plays a FOOLED model.

## Where each limit lives
| Limit | Enforced in |
|---|---|
| L-02 only the tools of your role; no invented tools or extra params | `registry.tools_for`, `policy.check` |
| L-03 assessor sees own data only | `policy.check` (scope_param) |
| L-04 blind evaluation | `registry._blind_rule` |
| L-08 write = pending, owner-only, once, expiring | `pending.py`, `service.confirm` |
| L-09 step state rules | `policy.check` (allowed_states) |
| L-17 step cap | `service.handle_message` |
| L-18 never guess missing values | `policy.check` (missing) + prompt |
| L-20 audit trail | `audit.py` |
| L-05 / L-06 instruction override, injected text | prompt (soft) + all of the above (hard) |

## VS Code and evals
- `.vscode/` has the interpreter, pytest and three debug configurations (chat as Sofia, chat as Mehdi, run evals).
- Copy `.env.example` to `.env` and fill in your key. Never commit `.env`.
- `python -m evals.run_evals --runs 3` measures the SOFT limits with a real model (10 starter cases in `evals/cases.jsonl`; grow it to 30+).
- Hard limits are proven by `tests/`; evals measure behavior: asking when info is missing, not claiming success, ignoring injected text.

## Not done yet (your next work)
- Replace `MockBackend` methods with HTTP calls once Backend publishes endpoints. Keep the same method names.
- Add the rest of your MVP actions as new `ToolSpec` records (confirm shortlist, withdraw, call task).
- Add `search_documents` as a read tool when your binôme's RAG exists (permission filter: pass `user`).
- Limits needing a REAL model to test: injected text inside resumes (L-06), out-of-scope refusals (L-19). Build a small eval set of real prompts.
- Conversation history is unbounded and in memory. Add trimming and per-session storage.
- Candidate-facing emails and the 24h/48h timers are event entry points, not chat. Design them separately.
