from app.backend_mapping import (
    request_from_backend,
    request_to_backend_create,
    request_to_backend_update,
    request_status_to_backend,
    request_status_from_backend,
    request_id_to_backend,
    request_id_from_backend,
    application_id_to_backend,
    application_id_from_backend,
    application_status_from_backend,
)


def test_request_id_round_trip():
    assert request_id_to_backend("R-2") == 2
    assert request_id_from_backend(2) == "R-2"
    assert request_id_from_backend("2") == "R-2"


def test_application_id_round_trip():
    assert application_id_to_backend("A-11") == 11
    assert application_id_from_backend(11) == "A-11"


def test_request_status_mapping():
    assert request_status_to_backend("SUBMITTED") == "submitted"
    assert request_status_to_backend("needs_info") == "needs_info"
    assert request_status_from_backend("needs_info") == "NEEDS_INFO"
    assert request_status_from_backend("APPROVED") == "APPROVED"


def test_request_from_backend_maps_fields():
    data = {
        "id": 2,
        "position_title": "Cloud Engineer",
        "reason": "Replace departing engineer",
        "number_of_positions": 1,
        "locations": ["Remote"],
        "responsibilities": "Maintain CI/CD and Kubernetes clusters",
        "must_have_skills": ["kubernetes", "linux"],
        "learnable_skills": ["terraform"],
        "status": "submitted",
        "created_by_id": 7,
        "review_notes": None,
    }
    req = request_from_backend(data)
    assert req["id"] == "R-2"
    assert req["title"] == "Cloud Engineer"
    assert req["positions"] == 1
    assert req["location"] == "Remote"
    assert req["status"] == "SUBMITTED"
    assert req["manager_id"] == "7"
    assert req["must_have_skills"] == ["kubernetes", "linux"]


def test_request_to_backend_create_maps_fields():
    payload = request_to_backend_create({
        "title": "Frontend Developer",
        "reason": "Support Q1 portal launch",
        "positions": 1,
        "location": "Algiers",
        "responsibilities": "Build recruitment UI screens",
        "must_have_skills": ["typescript", "react"],
        "learnable_skills": ["nextjs"],
    })
    assert payload == {
        "position_title": "Frontend Developer",
        "reason": "Support Q1 portal launch",
        "number_of_positions": 1,
        "locations": ["Algiers"],
        "responsibilities": "Build recruitment UI screens",
        "must_have_skills": ["typescript", "react"],
        "learnable_skills": ["nextjs"],
    }


def test_request_to_backend_update_only_present_fields():
    payload = request_to_backend_update({"title": "New title", "positions": 2})
    assert payload == {"position_title": "New title", "number_of_positions": 2}


def test_request_to_backend_update_maps_location_to_list():
    payload = request_to_backend_update({"location": "Algiers"})
    assert payload == {"locations": ["Algiers"]}


def test_application_status_from_backend():
    assert application_status_from_backend("shortlist_confirmed") == "SHORTLISTED"
    assert application_status_from_backend("submitted") == "NEW"
    assert application_status_from_backend("not_shortlisted") == "REJECTED"
