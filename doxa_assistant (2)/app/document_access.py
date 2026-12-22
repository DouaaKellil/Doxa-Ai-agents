"""Permission-aware CV search. Access is decided by code, before retrieval.

The model and the caller never pass candidate or job ids: the allowed set comes
from the backend for the authenticated user and is applied to the retrieval.
CV text is data - it is quoted and capped, never returned in full.
"""
MAX_QUOTE_CHARS = 200


def _candidate_applications(backend):
    mapping = {}
    for app_id, app in backend.applications.items():
        mapping.setdefault(app["candidate"], []).append(app_id)
    return mapping


def _clean(text):
    return " ".join(str(text or "").split())


def search_documents(user, query, backend, search_fn):
    """Search only the CVs this user may access.

    Returns compact results: application_id, suggestion, a quote of at most
    MAX_QUOTE_CHARS characters and the page. No candidate or job id is taken
    from the caller; the allowed set is computed from the backend and used to
    filter retrieval before anything is read. Anything outside the allowed set
    is dropped even if the retriever returns it.
    """
    allowed_apps = backend.accessible_application_ids(user.id, user.role)
    if not allowed_apps:
        return {"results": [], "denied": True,
                "reason": "No applications are assigned to you."}

    allowed_candidates = {
        backend.get_application(app_id)["candidate"] for app_id in allowed_apps
    }
    if search_fn is None:
        return {"results": [], "denied": False, "error": "search_unavailable",
                "reason": "CV search is unavailable right now."}
    # Retrieval is filtered to the allowed candidates before anything is read.
    try:
        passages = search_fn(query, candidate_ids=sorted(allowed_candidates))
    except Exception:
        return {"results": [], "denied": False, "error": "search_unavailable",
                "reason": "CV search is unavailable right now."}

    cand_to_apps = _candidate_applications(backend)
    results = []
    for passage in passages or []:
        candidate_id = passage.get("candidate_id")
        if candidate_id not in allowed_candidates:
            continue  # deny anything outside the allowed set, even if returned
        app_ids = cand_to_apps.get(candidate_id, [])
        results.append({
            "application_id": app_ids[0] if app_ids else None,
            "candidate_id": candidate_id,
            "suggestion": _clean(passage.get("suggestion", "")),
            "source": _clean(passage.get("source", "")) or None,
            "quote": _clean(passage.get("text", ""))[:MAX_QUOTE_CHARS],
            "page": passage.get("page"),
        })
    return {"results": results, "denied": False}
