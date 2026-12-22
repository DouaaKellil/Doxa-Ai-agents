import pytest

from app.composite_backend import CompositeBackend
from app.mock_backend import BackendError


class FakeReal:
    def __init__(self):
        self.calls = []

    def get_request(self, request_id):
        self.calls.append(("get_request", request_id))
        return {"id": request_id}


class FakeMock:
    def __init__(self):
        self.calls = []

    def get_request_history(self, request_id):
        self.calls.append(("get_request_history", request_id))
        return ["mock-history"]


def test_real_request_id_never_reaches_mock():
    real, mock = FakeReal(), FakeMock()
    b = CompositeBackend(real=real, mock=mock)
    with pytest.raises(BackendError):
        b.get_request_history("R-2")
    assert mock.calls == []


def test_hybrid_mode_hides_mock_only_history_tool():
    from app.mock_backend import MockBackend
    from app.registry import tools_for
    from app.composite_backend import CompositeBackend

    class FakeReal:
        def me(self):
            return {"id": 1, "roles": ["hr"]}

    hybrid = CompositeBackend(real=FakeReal(), mock=MockBackend())
    names = [s.name for s in tools_for("hr", backend=hybrid)]
    assert "get_request_history" not in names
    # real-backed request tools remain
    assert "list_requests" in names
    assert "approve_request" in names
