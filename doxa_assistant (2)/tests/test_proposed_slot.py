"""A proposed slot blocks both sides and is rechecked before the candidate accepts."""
import pytest

from app.mock_backend import BackendError, MockBackend


def backend_with_proposed_slot():
    backend = MockBackend()
    # Lina is busy at 14:00, so I-1 gets a proposed time of 16:00.
    backend.interviews["I-9"] = {
        "candidate": "C-99", "assessor": "lina",
        "slot": "2026-12-22T14:00", "status": "SCHEDULED",
    }
    plan = backend.propose_replan(
        "mehdi", "absent", "2026-12-22T14:00", "2026-12-22T15:00",
    )
    backend.apply_replan(
        plan, "mehdi", "absent", "2026-12-22T14:00", "2026-12-22T15:00",
    )
    return backend


def test_proposed_time_blocks_evaluator_and_candidate():
    backend = backend_with_proposed_slot()
    assert backend.interviews["I-1"]["status"] == "PROPOSED"
    assert not backend.is_evaluator_available("mehdi", "2026-12-22T16:00")
    assert not backend.is_candidate_available("C-11", "2026-12-22T16:00")


def test_confirm_proposed_slot_rechecks_evaluator():
    backend = backend_with_proposed_slot()
    backend.interviews["I-10"] = {
        "candidate": "C-99", "assessor": "mehdi",
        "slot": "2026-12-22T16:00", "status": "SCHEDULED",
    }
    with pytest.raises(BackendError, match="evaluator_unavailable"):
        backend.confirm_proposed_slot("I-1", accepted=True)
    assert backend.interviews["I-1"]["slot"] == "2026-12-22T14:00"
    assert backend.interviews["I-1"]["status"] == "PROPOSED"


def test_confirm_proposed_slot_rechecks_candidate():
    backend = backend_with_proposed_slot()
    backend.interviews["I-10"] = {
        "candidate": "C-11", "assessor": "lina",
        "slot": "2026-12-22T16:00", "status": "SCHEDULED",
    }
    with pytest.raises(BackendError, match="candidate_unavailable"):
        backend.confirm_proposed_slot("I-1", accepted=True)
    assert backend.interviews["I-1"]["slot"] == "2026-12-22T14:00"
    assert backend.interviews["I-1"]["status"] == "PROPOSED"
