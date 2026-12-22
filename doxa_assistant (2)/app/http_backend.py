"""HTTP adapter for the real DOXA backend (covered parts only).

Covers: auth/me, recruitment requests, application reads.
Never logs or stores the bearer token in audit/history.
"""

import httpx

from .backend_mapping import (
    request_from_backend,
    request_to_backend_create,
    request_to_backend_update,
    request_id_to_backend,
    application_id_to_backend,
    application_status_from_backend,
    request_status_from_backend,
)
from .mock_backend import BackendError, NotFound


class HttpBackendError(BackendError):
    def __init__(self, status_code, detail=""):
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"http_{status_code}:{detail}")


class HttpBackend:
    def __init__(self, base_url, token, client=None, timeout=10.0):
        self.base_url = base_url.rstrip("/")
        self._token = token
        self._client = client or httpx.Client(base_url=self.base_url, timeout=timeout)

    def _headers(self):
        return {"Authorization": f"Bearer {self._token}"}

    def _request(self, method, path, **kwargs):
        resp = self._client.request(method, path, headers=self._headers(), **kwargs)
        if resp.status_code == 404:
            raise NotFound(f"http_404:{path}")
        if resp.status_code >= 400:
            detail = ""
            try:
                data = resp.json()
                detail = data.get("detail", data) if isinstance(data, dict) else data
            except Exception:
                detail = resp.text
            raise HttpBackendError(resp.status_code, detail)
        if resp.status_code == 204 or not resp.content:
            return None
        return resp.json()

    # ---- auth ----
    def me(self):
        return self._request("GET", "/api/auth/me")

    # ---- requests ----
    def list_requests(self, status=None):
        data = self._request("GET", "/api/recruitment-requests")
        items = [request_from_backend(r) for r in data]
        if status is not None:
            wanted = str(status).upper()
            items = [r for r in items if r.get("status") == wanted]
        return items

    def get_request(self, request_id):
        data = self._request("GET", f"/api/recruitment-requests/{request_id_to_backend(request_id)}")
        return request_from_backend(data)

    def get_my_requests(self, manager_id, status=None):
        data = self._request("GET", "/api/recruitment-requests")
        items = [request_from_backend(r) for r in data]
        mine = [r for r in items if str(r.get("manager_id")) == str(manager_id)]
        if status is not None:
            wanted = str(status).upper()
            mine = [r for r in mine if r.get("status") == wanted]
        return mine

    def save_request_draft(self, manager_id, request_id=None, **fields):
        # manager_id/token identity is enforced by backend; kept for interface compatibility.
        if request_id is None:
            payload = request_to_backend_create(fields)
            data = self._request("POST", "/api/recruitment-requests", json=payload)
            return request_from_backend(data)
        payload = request_to_backend_update(fields)
        data = self._request(
            "PATCH",
            f"/api/recruitment-requests/{request_id_to_backend(request_id)}",
            json=payload,
        )
        return request_from_backend(data)

    def submit_request(self, request_id, manager_id):
        data = self._request("POST", f"/api/recruitment-requests/{request_id_to_backend(request_id)}/submit")
        return request_from_backend(data)

    def approve_request(self, request_id, hr_id, reason=None):
        body = {"status": "approved"}
        if reason is not None:
            body["review_notes"] = str(reason)
        data = self._request(
            "POST",
            f"/api/recruitment-requests/{request_id_to_backend(request_id)}/review",
            json=body,
        )
        return request_from_backend(data)

    def ask_clarification(self, request_id, hr_id, reason):
        body = {"status": "needs_info", "review_notes": str(reason)}
        data = self._request(
            "POST",
            f"/api/recruitment-requests/{request_id_to_backend(request_id)}/review",
            json=body,
        )
        return request_from_backend(data)

    def deny_request(self, request_id, hr_id, reason):
        body = {"status": "denied", "review_notes": str(reason)}
        data = self._request(
            "POST",
            f"/api/recruitment-requests/{request_id_to_backend(request_id)}/review",
            json=body,
        )
        return request_from_backend(data)

    # ---- applications (reads) ----
    def get_application(self, application_id):
        data = self._request("GET", f"/api/applications/{application_id_to_backend(application_id)}")
        return self._map_application(data)

    def list_applications(self):
        data = self._request("GET", "/api/applications")
        return [self._map_application(a) for a in data]

    def accessible_application_ids(self, user_id, role):
        # Backend scopes list by authenticated role; we return mapped ids.
        return [a["id"] for a in self.list_applications()]

    def _map_application(self, data):
        mapped = {
            "id": f"A-{int(data['id'])}",
            "candidate_id": str(data.get("candidate_id")) if data.get("candidate_id") is not None else None,
            "job_posting_id": data.get("job_posting_id"),
            "candidate": data.get("applicant_name") or (f"C-{data.get('candidate_id')}" if data.get("candidate_id") is not None else None),
            "status": application_status_from_backend(data.get("status")),
            "raw_status": data.get("status"),
        }
        # keep job key for compatibility with mock shape when possible
        if data.get("job_posting_id") is not None:
            mapped["job"] = f"J-{data['job_posting_id']}"
        return mapped
