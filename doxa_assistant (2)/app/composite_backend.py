"""Composite backend: route selected methods to real backend, rest to mock.

Default is mock. Real is used only for covered request methods and application reads.
"""

from .mock_backend import BackendError

# Methods delegated to the real backend when configured.
REAL_METHODS = {
    # auth
    "me",
    # requests (covered)
    "list_requests",
    "get_my_requests",
    "get_request",
    "save_request_draft",
    "submit_request",
    "approve_request",
    "ask_clarification",
    "deny_request",
    # application reads (covered)
    "get_application",
    "accessible_application_ids",
    "list_applications",
}

# In hybrid mode these would mix real ids with mock-only data.
HYBRID_BLOCKED = {
    "get_request_history",
}


class CompositeBackend:
    hybrid = True

    def __init__(self, real, mock):
        self.real = real
        self.mock = mock

    def __getattr__(self, name):
        if name in HYBRID_BLOCKED:
            raise BackendError(f"disabled_in_hybrid:{name}")
        if name in REAL_METHODS:
            return getattr(self.real, name)
        return getattr(self.mock, name)
