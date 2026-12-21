"""Step 3 tests: MockBackend hiring requests, state transitions, ownership, and history."""
import pytest

from app.mock_backend import BackendError, MockBackend, NotFound

HISTORY_KEYS = {"actor", "role", "from", "to", "reason", "time"}
REQUIRED_FIELDS = {
    "title": "Backend Engineer",
    "reason": "Replace departing engineer",
    "positions": 1,
    "location": "Algiers",
    "responsibilities": "Build and maintain APIs",
    "must_have_skills": ["python", "sql"],
}


def make_backend():
    return MockBackend(now="2026-12-21T10:00:00")


def test_seeded_requests_cover_multiple_managers_states_and_history():
    b = make_backend()
    all_reqs = b.list_requests()

    managers = {r["manager_id"] for r in all_reqs}
    states = {r["status"] for r in all_reqs}

    assert len(managers) >= 2
    assert states == {"DRAFT", "SUBMITTED", "NEEDS_INFO", "APPROVED", "DENIED"}
    for r in all_reqs:
        assert r["history"], r["id"]
        for entry in r["history"]:
            assert set(entry) == HISTORY_KEYS


def test_get_my_requests_and_list_requests_filtering():
    b = make_backend()
    nadia_reqs = b.get_my_requests("nadia")
    karim_reqs = b.get_my_requests("karim")

    assert nadia_reqs and karim_reqs
    assert {r["manager_id"] for r in nadia_reqs} == {"nadia"}
    assert {r["manager_id"] for r in karim_reqs} == {"karim"}
    assert all(r["status"] == "SUBMITTED" for r in b.list_requests(status="SUBMITTED"))
    assert all(r["status"] == "DRAFT" for r in b.get_my_requests("nadia", status="DRAFT"))

    with pytest.raises(BackendError, match="bad_status"):
        b.list_requests(status="PENDING")


def test_save_request_draft_create_and_edit_own_only():
    b = make_backend()
    created = b.save_request_draft("nadia", title="Data Analyst", positions=2)
    rid = created["id"]

    assert created["status"] == "DRAFT"
    assert created["manager_id"] == "nadia"
    assert created["title"] == "Data Analyst"
    assert created["positions"] == 2
    assert created["history"][-1] == {
        "actor": "nadia",
        "role": "manager",
        "from": None,
        "to": "DRAFT",
        "reason": "Draft created",
        "time": "2026-12-21T10:00:00",
    }

    updated = b.save_request_draft("nadia", request_id=rid, location="Remote")
    assert updated["location"] == "Remote"
    assert updated["title"] == "Data Analyst"

    # Manager can also edit own NEEDS_INFO request
    needs_info = b.get_my_requests("nadia", status="NEEDS_INFO")[0]
    edited_ni = b.save_request_draft("nadia", request_id=needs_info["id"], location="Oran")
    assert edited_ni["status"] == "NEEDS_INFO"
    assert edited_ni["location"] == "Oran"

    # Cannot edit another manager's request
    with pytest.raises(BackendError, match="not_owner"):
        b.save_request_draft("karim", request_id=rid, title="Hijack")

    # Cannot edit non-editable states
    for state in ("SUBMITTED", "APPROVED", "DENIED"):
        req = b.list_requests(status=state)[0]
        with pytest.raises(BackendError, match="bad_state"):
            b.save_request_draft(req["manager_id"], request_id=req["id"], title="Change")

    with pytest.raises(NotFound):
        b.save_request_draft("nadia", request_id="R-999", title="Missing")


def test_submit_request_allowed_transitions_and_history():
    b = make_backend()
    draft = b.save_request_draft("nadia", **REQUIRED_FIELDS)
    submitted = b.submit_request(draft["id"], "nadia")

    assert submitted["status"] == "SUBMITTED"
    assert submitted["history"][-1] == {
        "actor": "nadia",
        "role": "manager",
        "from": "DRAFT",
        "to": "SUBMITTED",
        "reason": REQUIRED_FIELDS["reason"],
        "time": "2026-12-21T10:00:00",
    }

    ni = b.get_my_requests("nadia", status="NEEDS_INFO")[0]
    b.save_request_draft("nadia", request_id=ni["id"], **REQUIRED_FIELDS)
    resubmitted = b.submit_request(ni["id"], "nadia")
    assert resubmitted["status"] == "SUBMITTED"
    assert resubmitted["history"][-1]["from"] == "NEEDS_INFO"
    assert resubmitted["history"][-1]["to"] == "SUBMITTED"
    assert resubmitted["history"][-1]["actor"] == "nadia"
    assert resubmitted["history"][-1]["role"] == "manager"


@pytest.mark.parametrize("field,bad_value", [
    ("title", ""),
    ("title", "   "),
    ("reason", ""),
    ("positions", None),
    ("positions", 0),
    ("positions", True),
    ("location", ""),
    ("responsibilities", "  "),
    ("must_have_skills", []),
    ("must_have_skills", ["  "]),
])
def test_submit_refuses_missing_or_blank_required_fields(field, bad_value):
    b = make_backend()
    data = dict(REQUIRED_FIELDS)
    data[field] = bad_value
    draft = b.save_request_draft("nadia", **data)

    with pytest.raises(BackendError, match="missing_fields"):
        b.submit_request(draft["id"], "nadia")

    assert b.get_request(draft["id"])["status"] == "DRAFT"


def test_submit_refuses_other_manager_and_disallowed_states():
    b = make_backend()
    draft = b.save_request_draft("nadia", **REQUIRED_FIELDS)

    with pytest.raises(BackendError, match="not_owner"):
        b.submit_request(draft["id"], "karim")

    for state in ("SUBMITTED", "APPROVED", "DENIED"):
        req = b.list_requests(status=state)[0]
        with pytest.raises(BackendError, match="bad_state"):
            b.submit_request(req["id"], req["manager_id"])


def test_hr_approve_clarification_deny_allowed_and_history():
    b = make_backend()
    d1 = b.save_request_draft("nadia", **REQUIRED_FIELDS)
    b.submit_request(d1["id"], "nadia")

    ni = b.ask_clarification(d1["id"], "hanane", "Clarify budget")
    assert ni["status"] == "NEEDS_INFO"
    assert ni["history"][-1] == {
        "actor": "hanane",
        "role": "hr",
        "from": "SUBMITTED",
        "to": "NEEDS_INFO",
        "reason": "Clarify budget",
        "time": "2026-12-21T10:00:00",
    }

    b.submit_request(d1["id"], "nadia")
    approved = b.approve_request(d1["id"], "hanane", "Approved for Q1")
    assert approved["status"] == "APPROVED"
    assert approved["history"][-1]["from"] == "SUBMITTED"
    assert approved["history"][-1]["to"] == "APPROVED"
    assert approved["history"][-1]["actor"] == "hanane"
    assert approved["history"][-1]["role"] == "hr"

    history = b.get_request_history(d1["id"])
    assert [(h["from"], h["to"], h["role"]) for h in history] == [
        (None, "DRAFT", "manager"),
        ("DRAFT", "SUBMITTED", "manager"),
        ("SUBMITTED", "NEEDS_INFO", "hr"),
        ("NEEDS_INFO", "SUBMITTED", "manager"),
        ("SUBMITTED", "APPROVED", "hr"),
    ]

    d2 = b.save_request_draft("karim", **REQUIRED_FIELDS)
    b.submit_request(d2["id"], "karim")
    denied = b.deny_request(d2["id"], "hanane", "Headcount frozen")
    assert denied["status"] == "DENIED"
    assert denied["history"][-1] == {
        "actor": "hanane",
        "role": "hr",
        "from": "SUBMITTED",
        "to": "DENIED",
        "reason": "Headcount frozen",
        "time": "2026-12-21T10:00:00",
    }


def test_hr_refuses_blank_reason_for_clarification_and_deny():
    b = make_backend()
    req = b.list_requests(status="SUBMITTED")[0]

    for blank in ("", "   ", None):
        with pytest.raises(BackendError, match="blank_reason"):
            b.ask_clarification(req["id"], "hanane", blank)
        with pytest.raises(BackendError, match="blank_reason"):
            b.deny_request(req["id"], "hanane", blank)

    assert b.get_request(req["id"])["status"] == "SUBMITTED"


@pytest.mark.parametrize("state", ["DRAFT", "NEEDS_INFO", "APPROVED", "DENIED"])
def test_hr_refuses_transitions_from_non_submitted_states(state):
    b = make_backend()
    req = b.list_requests(status=state)[0]

    with pytest.raises(BackendError, match="bad_state"):
        b.approve_request(req["id"], "hanane")
    with pytest.raises(BackendError, match="bad_state"):
        b.ask_clarification(req["id"], "hanane", "Need details")
    with pytest.raises(BackendError, match="bad_state"):
        b.deny_request(req["id"], "hanane", "Not approved")

    assert b.get_request(req["id"])["status"] == state


def test_give_candidate_opinion_is_advisory_only():
    b = make_backend()
    # A-15 belongs to J-2 -> R-6 (nadia's approved request) and is SHORTLISTED.
    before = b.get_application("A-15")["status"]
    out = b.give_candidate_opinion("A-15", "nadia", "Strong API design background.")

    assert out["application_id"] == "A-15"
    assert out["manager_id"] == "nadia"
    assert out["opinion"] == "Strong API design background."
    assert out["advisory"] is True
    assert out["time"] == "2026-12-21T10:00:00"
    assert b.get_application("A-15")["status"] == before

    # Another manager's SHORTLISTED application (A-14 -> J-1 -> R-4, karim) is denied.
    with pytest.raises(BackendError, match="not_owner"):
        b.give_candidate_opinion("A-14", "nadia", "Not my hiring request")

    # Non-SHORTLISTED application on own request (A-13 is NEW on J-2) is denied.
    with pytest.raises(BackendError, match="bad_state"):
        b.give_candidate_opinion("A-13", "nadia", "Too early")

    # Rejected application on karim's request (A-12 is REJECTED on J-1) is denied.
    with pytest.raises(BackendError, match="bad_state"):
        b.give_candidate_opinion("A-12", "karim", "Rejected already")

    with pytest.raises(BackendError, match="blank_opinion"):
        b.give_candidate_opinion("A-15", "nadia", "   ")
    with pytest.raises(NotFound):
        b.give_candidate_opinion("A-999", "nadia", "Looks good")


def test_learnable_skills_is_optional_and_editable():
    b = make_backend()
    created = b.save_request_draft("nadia", **REQUIRED_FIELDS)
    assert created["learnable_skills"] == []

    updated = b.save_request_draft("nadia", request_id=created["id"], learnable_skills=["docker", "go"])
    assert updated["learnable_skills"] == ["docker", "go"]

    # Submits fine without learnable_skills
    plain = b.save_request_draft("nadia", **REQUIRED_FIELDS)
    submitted = b.submit_request(plain["id"], "nadia")
    assert submitted["status"] == "SUBMITTED"
    assert submitted["learnable_skills"] == []


def test_get_request_history_unknown_raises():
    b = make_backend()
    with pytest.raises(NotFound):
        b.get_request_history("R-999")
