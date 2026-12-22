import httpx
import pytest

from app.http_backend import HttpBackend
from app.mock_backend import BackendError, NotFound


def make_backend(handler):
    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport, base_url="https://backend.test")
    return HttpBackend("https://backend.test", token="test-token", client=client)


def test_me_sends_bearer_token_and_returns_user():
    seen = {}

    def handler(request: httpx.Request):
        seen["auth"] = request.headers.get("authorization")
        seen["path"] = request.url.path
        return httpx.Response(200, json={
            "id": 7, "full_name": "Nadia", "email": "n@example.com",
            "department": "Eng", "is_active": True, "roles": ["manager", "hr"],
            "created_at": "2026-01-01T00:00:00Z",
        })

    b = make_backend(handler)
    me = b.me()
    assert seen["auth"] == "Bearer test-token"
    assert seen["path"] == "/api/auth/me"
    assert me["id"] == 7
    assert me["roles"] == ["manager", "hr"]


def test_list_requests_maps_backend_shape():
    def handler(request: httpx.Request):
        assert request.url.path == "/api/recruitment-requests"
        assert request.headers.get("authorization") == "Bearer test-token"
        return httpx.Response(200, json=[{
            "id": 2, "position_title": "Cloud Engineer", "reason": "Replace",
            "number_of_positions": 1, "locations": ["Remote"], "responsibilities": "Maintain CI/CD and Kubernetes clusters",
            "must_have_skills": ["kubernetes"], "learnable_skills": [],
            "status": "submitted", "created_by_id": 7, "review_notes": None,
        }])

    b = make_backend(handler)
    items = b.list_requests()
    assert items[0]["id"] == "R-2"
    assert items[0]["title"] == "Cloud Engineer"
    assert items[0]["status"] == "SUBMITTED"
    assert items[0]["manager_id"] == "7"


def test_get_my_requests_filters_by_manager_and_status():
    def handler(request: httpx.Request):
        return httpx.Response(200, json=[
            {"id": 1, "position_title": "A", "reason": "r", "number_of_positions": 1,
             "locations": ["Algiers"], "responsibilities": "x" * 100,
             "must_have_skills": [], "learnable_skills": [], "status": "draft",
             "created_by_id": 7, "review_notes": None},
            {"id": 2, "position_title": "B", "reason": "r", "number_of_positions": 1,
             "locations": ["Algiers"], "responsibilities": "x" * 100,
             "must_have_skills": [], "learnable_skills": [], "status": "submitted",
             "created_by_id": 7, "review_notes": None},
            {"id": 3, "position_title": "C", "reason": "r", "number_of_positions": 1,
             "locations": ["Algiers"], "responsibilities": "x" * 100,
             "must_have_skills": [], "learnable_skills": [], "status": "draft",
             "created_by_id": 99, "review_notes": None},
        ])

    b = make_backend(handler)
    items = b.get_my_requests("7", status="DRAFT")
    assert [i["id"] for i in items] == ["R-1"]


def test_save_request_draft_create_posts_mapped_payload():
    seen = {}

    def handler(request: httpx.Request):
        seen["method"] = request.method
        seen["path"] = request.url.path
        seen["json"] = request.read().decode()
        return httpx.Response(201, json={
            "id": 9, "position_title": "Frontend Developer", "reason": "Need",
            "number_of_positions": 1, "locations": ["Algiers"], "responsibilities": "Build UI",
            "must_have_skills": ["react"], "learnable_skills": [], "status": "draft",
            "created_by_id": 7, "review_notes": None,
        })

    b = make_backend(handler)
    out = b.save_request_draft("7", title="Frontend Developer", reason="Need", positions=1,
                               location="Algiers", responsibilities="Build UI",
                               must_have_skills=["react"], learnable_skills=[])
    assert seen["method"] == "POST"
    assert seen["path"] == "/api/recruitment-requests"
    assert '"position_title":"Frontend Developer"' in seen["json"]
    assert '"number_of_positions":1' in seen["json"]
    assert '"locations":["Algiers"]' in seen["json"]
    assert out["id"] == "R-9"
    assert out["status"] == "DRAFT"


def test_approve_request_maps_reason_to_review_notes():
    seen = {}

    def handler(request: httpx.Request):
        seen["path"] = request.url.path
        seen["json"] = request.read().decode()
        return httpx.Response(200, json={
            "id": 2, "position_title": "Cloud Engineer", "reason": "Replace",
            "number_of_positions": 1, "locations": ["Remote"], "responsibilities": "x" * 100,
            "must_have_skills": [], "learnable_skills": [], "status": "approved",
            "created_by_id": 7, "review_notes": "ok",
        })

    b = make_backend(handler)
    out = b.approve_request("R-2", "hr-1", reason="ok")
    assert seen["path"] == "/api/recruitment-requests/2/review"
    assert '"status":"approved"' in seen["json"]
    assert '"review_notes":"ok"' in seen["json"]
    assert out["status"] == "APPROVED"


def test_http_errors_map_to_backend_errors():
    def handler(request: httpx.Request):
        code = int(request.url.path.rsplit("/", 1)[-1])
        return httpx.Response(code, json={"detail": "x"})

    b = make_backend(handler)
    with pytest.raises(BackendError) as e401:
        b._request("GET", "/401")
    assert "401" in str(e401.value)
    with pytest.raises(BackendError) as e403:
        b._request("GET", "/403")
    assert "403" in str(e403.value)
    with pytest.raises(BackendError) as e409:
        b._request("GET", "/409")
    assert "409" in str(e409.value)
    with pytest.raises(NotFound):
        b._request("GET", "/404")
