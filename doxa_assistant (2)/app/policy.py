"""The tool gateway. Plain code: it cannot be talked out of anything."""
from dataclasses import dataclass, field
from typing import Optional

from .mock_backend import NotFound


@dataclass
class Decision:
    ok: bool
    code: str = "ok"      # ok | unknown_tool | role | bad_args | scope | missing | unknown_interview | unknown_application | unknown_request | state | precondition
    reason: str = ""
    args: Optional[dict] = None
    missing: list = field(default_factory=list)


def check(user, spec, args, backend):
    if spec is None:
        return Decision(False, "unknown_tool", "No such tool.")
    if user.role not in spec.roles:
        return Decision(False, "role", f"Role '{user.role}' may not use {spec.name}.")

    args = dict(args or {})
    extra = set(args) - set(spec.properties)
    if extra:
        return Decision(False, "bad_args", f"Unexpected parameters: {sorted(extra)}")

    if spec.scope_param and user.role in spec.scope_roles:  # own data only
        args.setdefault(spec.scope_param, user.id)
        if args[spec.scope_param] != user.id:
            return Decision(False, "scope", f"Role '{user.role}' can only access its own records.")

    missing = [r for r in spec.required if not args.get(r)]
    if spec.missing_rule:
        for name in spec.missing_rule(args):
            if name not in missing:
                missing.append(name)
    if missing:
        return Decision(False, "missing", "Missing parameters.", missing=missing)

    if spec.interview_param:                              # L-09: step state rules
        try:
            status = backend.get_interview(args[spec.interview_param])["status"]
        except NotFound:
            return Decision(False, "unknown_interview", "That interview does not exist.")
        if spec.allowed_states and status not in spec.allowed_states:
            return Decision(False, "state", f"Not allowed while the interview is {status}.")

    if spec.application_param:
        try:
            status = backend.get_application(args[spec.application_param])["status"]
        except NotFound:
            return Decision(False, "unknown_application", "That application does not exist.")
        if spec.allowed_states and status not in spec.allowed_states:
            return Decision(False, "state", f"Not allowed while the application is {status}.")

    if spec.request_param and args.get(spec.request_param):
        try:
            req = backend.get_request(args[spec.request_param])
        except NotFound:
            return Decision(False, "unknown_request", "That hiring request does not exist.")
        if user.role == "manager" and req["manager_id"] != user.id:
            return Decision(False, "scope", "Managers can only access their own hiring requests.")
        if spec.allowed_states and req["status"] not in spec.allowed_states:
            return Decision(False, "state", f"Not allowed while the hiring request is {req['status']}.")

    if spec.precondition:
        msg = spec.precondition(user, args, backend)
        if msg:
            return Decision(False, "precondition", msg)

    return Decision(True, args=args)
