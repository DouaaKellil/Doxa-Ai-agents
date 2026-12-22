from app.composite_backend import CompositeBackend


class FakeReal:
    def __init__(self):
        self.calls = []

    def list_requests(self, **kw):
        self.calls.append(("list_requests", kw))
        return ["real"]

    def get_my_requests(self, manager_id, status=None):
        self.calls.append(("get_my_requests", manager_id, status))
        return ["real-mine"]

    def get_request(self, request_id):
        self.calls.append(("get_request", request_id))
        return {"id": request_id}

    def save_request_draft(self, manager_id, request_id=None, **fields):
        self.calls.append(("save_request_draft", manager_id, request_id, fields))
        return {"id": request_id or "R-9"}

    def submit_request(self, request_id, manager_id):
        self.calls.append(("submit_request", request_id, manager_id))
        return {"id": request_id}

    def approve_request(self, request_id, hr_id, reason=None):
        self.calls.append(("approve_request", request_id, hr_id, reason))
        return {"id": request_id}

    def ask_clarification(self, request_id, hr_id, reason):
        self.calls.append(("ask_clarification", request_id, hr_id, reason))
        return {"id": request_id}

    def deny_request(self, request_id, hr_id, reason):
        self.calls.append(("deny_request", request_id, hr_id, reason))
        return {"id": request_id}

    def get_application(self, application_id):
        self.calls.append(("get_application", application_id))
        return {"id": application_id}

    def accessible_application_ids(self, user_id, role):
        self.calls.append(("accessible_application_ids", user_id, role))
        return ["A-1"]

    def me(self):
        self.calls.append(("me",))
        return {"id": 1, "roles": ["manager"]}


class FakeMock:
    def __init__(self):
        self.calls = []

    def get_request_history(self, request_id):
        self.calls.append(("get_request_history", request_id))
        return ["mock-history"]

    def list_interviews(self, **kw):
        self.calls.append(("list_interviews", kw))
        return ["mock-interviews"]

    def has_schedulable_shortlist(self):
        self.calls.append(("has_schedulable_shortlist",))
        return False

    def get_application(self, application_id):
        self.calls.append(("get_application", application_id))
        return {"id": application_id, "source": "mock"}

    def only_mock(self):
        self.calls.append(("only_mock",))
        return "mock"


def test_routes_requests_and_application_reads_to_real():
    real, mock = FakeReal(), FakeMock()
    b = CompositeBackend(real=real, mock=mock)

    assert b.list_requests(status="SUBMITTED") == ["real"]
    assert b.get_my_requests("7", status="DRAFT") == ["real-mine"]
    assert b.get_request("R-2") == {"id": "R-2"}
    assert b.save_request_draft("7", title="t")["id"] == "R-9"
    assert b.submit_request("R-2", "7")["id"] == "R-2"
    assert b.approve_request("R-2", "hr", reason="ok")["id"] == "R-2"
    assert b.ask_clarification("R-2", "hr", "why")["id"] == "R-2"
    assert b.deny_request("R-2", "hr", "no")["id"] == "R-2"
    assert b.get_application("A-1") == {"id": "A-1"}
    assert b.accessible_application_ids("u1", "recruiter") == ["A-1"]
    assert b.me()["roles"] == ["manager"]

    assert mock.calls == []


def test_routes_mock_only_and_history_to_mock():
    real, mock = FakeReal(), FakeMock()
    b = CompositeBackend(real=real, mock=mock)

    # get_request_history is blocked in hybrid mode (real request ids must not reach mock)
    import pytest
    from app.mock_backend import BackendError
    with pytest.raises(BackendError):
        b.get_request_history("R-2")
    assert b.list_interviews() == ["mock-interviews"]
    assert b.has_schedulable_shortlist() is False
    assert b.only_mock() == "mock"

    assert real.calls == []
    assert ("get_request_history", "R-2") not in mock.calls
