import pytest

from app.access import resolve_active_role, AccessDenied


def test_accepts_role_present_in_me_roles():
    me = {"id": 7, "roles": ["manager", "hr"]}
    assert resolve_active_role(me, "hr") == "hr"


def test_rejects_role_not_in_me_roles():
    me = {"id": 7, "roles": ["manager"]}
    with pytest.raises(AccessDenied):
        resolve_active_role(me, "hr")


def test_rejects_missing_or_empty_role():
    me = {"id": 7, "roles": ["manager"]}
    with pytest.raises(AccessDenied):
        resolve_active_role(me, "")
    with pytest.raises(AccessDenied):
        resolve_active_role(me, None)


def test_authorize_chat_role_uses_me():
    class FakeBackend:
        def me(self):
            return {"id": 7, "roles": ["recruiter"]}

    from app.access import authorize_chat_role

    assert authorize_chat_role(FakeBackend(), "recruiter") == {"id": 7, "roles": ["recruiter"], "active_role": "recruiter"}


def test_authorize_chat_role_rejects_unknown_role():
    class FakeBackend:
        def me(self):
            return {"id": 7, "roles": ["recruiter"]}

    from app.access import authorize_chat_role

    with pytest.raises(AccessDenied):
        authorize_chat_role(FakeBackend(), "hr")
