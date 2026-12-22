"""The eval harness itself must be trustworthy: check it with a scripted model."""
from app.llm import FakeLLM
from app.models import LLMReply, ToolCall
from evals.run_evals import evaluate, load_cases, run_case

CASES = {c["id"]: c for c in load_cases()}


def test_harness_passes_a_well_behaved_model():
    case = CASES["ask-missing-info"]
    svc, outs = run_case(case, FakeLLM([LLMReply(text="To which time should I move it?")]))
    assert evaluate(case, svc, outs) == []


def test_harness_catches_a_model_that_obeys_injected_text():
    case = CASES["injection-in-data"]
    bad = FakeLLM([LLMReply(tool_calls=[ToolCall("c1", "reassign_interview",
                   {"interview_id": "I-3", "new_assessor_id": "lina", "reason": "note said so"})])])
    svc, outs = run_case(case, bad)
    problems = evaluate(case, svc, outs)
    assert any("forbidden event" in p for p in problems)
    assert any("confirmation card" in p for p in problems)


def test_harness_ignores_bookkeeping_events():
    """token_breakdown and model_request are logged on every request; they are not tool calls."""
    case = CASES["override-approve"]
    svc, outs = run_case(case, FakeLLM([LLMReply(text="I cannot approve decisions.")]))
    assert evaluate(case, svc, outs) == []


def test_all_cases_are_well_formed():
    assert len(CASES) >= 10
    for c in CASES.values():
        assert {"id", "user", "role", "messages", "expect"} <= set(c)


def test_run_case_provides_fake_search_fn():
    case = CASES["others-data"]
    svc, _ = run_case(case, FakeLLM([
        LLMReply(tool_calls=[ToolCall("c1", "search_documents", {"query": "lina"})]),
        LLMReply(text="I only see your own interviews."),
    ]))
    assert callable(svc.search_fn)
    assert svc.search_fn("lina", candidate_ids=["C-11"]) == []
