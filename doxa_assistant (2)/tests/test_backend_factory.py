import os

from app.backend_factory import build_backend
from app.composite_backend import CompositeBackend
from app.mock_backend import MockBackend


def test_default_is_mock(monkeypatch):
    monkeypatch.delenv("DOXA_BACKEND", raising=False)
    b = build_backend()
    assert isinstance(b, MockBackend)


def test_mock_mode(monkeypatch):
    monkeypatch.setenv("DOXA_BACKEND", "mock")
    b = build_backend()
    assert isinstance(b, MockBackend)


def test_http_mode_returns_composite(monkeypatch):
    monkeypatch.setenv("DOXA_BACKEND", "http")
    monkeypatch.setenv("DOXA_BACKEND_URL", "https://backend.test")
    b = build_backend(token="tok")
    assert isinstance(b, CompositeBackend)
