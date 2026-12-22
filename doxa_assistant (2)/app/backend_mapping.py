"""Pure mapping helpers between mock assistant shapes and real backend shapes.

No HTTP, no state. Keep mappings explicit and small.
"""

REQUEST_STATUS_TO_BACKEND = {
    "DRAFT": "draft",
    "SUBMITTED": "submitted",
    "APPROVED": "approved",
    "DENIED": "denied",
    "NEEDS_INFO": "needs_info",
}
REQUEST_STATUS_FROM_BACKEND = {v: k for k, v in REQUEST_STATUS_TO_BACKEND.items()}

# Mock application states are coarse; backend has finer states.
APP_STATUS_FROM_BACKEND = {
    "submitted": "NEW",
    "under_review": "NEW",
    "screened": "NEW",
    "shortlist_confirmed": "SHORTLISTED",
    "not_shortlisted": "REJECTED",
}


def request_id_to_backend(request_id):
    text = str(request_id)
    if text.startswith("R-"):
        text = text[2:]
    return int(text)


def request_id_from_backend(value):
    return f"R-{int(value)}"


def application_id_to_backend(application_id):
    text = str(application_id)
    if text.startswith("A-"):
        text = text[2:]
    return int(text)


def application_id_from_backend(value):
    return f"A-{int(value)}"


def request_status_to_backend(status):
    if status is None:
        return None
    text = str(status)
    return REQUEST_STATUS_TO_BACKEND.get(text.upper(), text.lower())


def request_status_from_backend(status):
    if status is None:
        return None
    text = str(status)
    return REQUEST_STATUS_FROM_BACKEND.get(text.lower(), text.upper())


def application_status_from_backend(status):
    if status is None:
        return None
    text = str(status).lower()
    return APP_STATUS_FROM_BACKEND.get(text, text.upper())


def _locations_to_location(locations):
    if locations is None:
        return ""
    if isinstance(locations, list):
        return locations[0] if locations else ""
    return str(locations)


def _location_to_locations(location):
    if location is None:
        return []
    if isinstance(location, list):
        return location
    text = str(location).strip()
    return [text] if text else []


def request_from_backend(data):
    """Map backend RecruitmentRequestRead -> mock-style request dict."""
    return {
        "id": request_id_from_backend(data["id"]),
        "manager_id": str(data["created_by_id"]) if data.get("created_by_id") is not None else None,
        "title": data.get("position_title", ""),
        "reason": data.get("reason", ""),
        "positions": data.get("number_of_positions"),
        "location": _locations_to_location(data.get("locations")),
        "responsibilities": data.get("responsibilities", ""),
        "must_have_skills": list(data.get("must_have_skills") or []),
        "learnable_skills": list(data.get("learnable_skills") or []),
        "status": request_status_from_backend(data.get("status")),
        "review_notes": data.get("review_notes"),
        "assigned_recruiter_id": (
            str(data["assigned_recruiter_id"]) if data.get("assigned_recruiter_id") is not None else None
        ),
        "history": [],
    }


def request_to_backend_create(args):
    """Map mock save_request_draft args -> backend RecruitmentRequestCreate."""
    return {
        "position_title": args.get("title", ""),
        "reason": args.get("reason", ""),
        "number_of_positions": args.get("positions"),
        "locations": _location_to_locations(args.get("location")),
        "responsibilities": args.get("responsibilities", ""),
        "must_have_skills": list(args.get("must_have_skills") or []),
        "learnable_skills": list(args.get("learnable_skills") or []),
    }


def request_to_backend_update(args):
    """Map mock save_request_draft patch args -> backend RecruitmentRequestUpdate."""
    mapping = {
        "title": "position_title",
        "reason": "reason",
        "positions": "number_of_positions",
        "location": "locations",
        "responsibilities": "responsibilities",
        "must_have_skills": "must_have_skills",
        "learnable_skills": "learnable_skills",
    }
    out = {}
    for src, dst in mapping.items():
        if src not in args:
            continue
        value = args[src]
        if src == "location":
            value = _location_to_locations(value)
        elif src in ("must_have_skills", "learnable_skills") and value is not None:
            value = list(value)
        out[dst] = value
    return out


def review_body_from_reason(reason, status):
    body = {"status": request_status_to_backend(status)}
    text = "" if reason is None else str(reason)
    if text.strip() or reason is not None:
        body["review_notes"] = text
    return body
