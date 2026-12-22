"""Select backend by environment. Mock stays default."""

import os

from .composite_backend import CompositeBackend
from .http_backend import HttpBackend
from .mock_backend import MockBackend


def build_backend(token=None, base_url=None):
    mode = os.environ.get("DOXA_BACKEND", "mock").strip().lower()
    if mode in ("", "mock"):
        return MockBackend()
    if mode == "http":
        url = base_url or os.environ.get("DOXA_BACKEND_URL", "")
        return CompositeBackend(real=HttpBackend(url, token=token), mock=MockBackend())
    raise ValueError(f"unknown DOXA_BACKEND mode: {mode}")
