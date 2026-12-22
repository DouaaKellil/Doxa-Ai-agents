"""Active-role validation against /api/auth/me roles."""


class AccessDenied(Exception):
    pass


def resolve_active_role(me, requested_role):
    roles = (me or {}).get("roles") or []
    role = (requested_role or "").strip()
    if not role or role not in roles:
        raise AccessDenied("requested role is not allowed for this user")
    return role


def authorize_chat_role(backend, requested_role):
    me = backend.me()
    active_role = resolve_active_role(me, requested_role)
    return {**me, "active_role": active_role}
