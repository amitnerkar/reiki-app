# app/security.py
from __future__ import annotations

import hmac
import secrets
from typing import Optional

from flask import abort, request, session

CSRF_SESSION_KEY = "_csrf_token"
CSRF_FIELD_NAME = "csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"


def csrf_token() -> str:
    """
    Per-session CSRF token for HTML forms.
    """
    token = session.get(CSRF_SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[CSRF_SESSION_KEY] = token
    return token


def _extract_token_from_request() -> Optional[str]:
    token = request.headers.get(CSRF_HEADER_NAME)
    if token:
        return token

    if request.form:
        return request.form.get(CSRF_FIELD_NAME)

    if request.is_json:
        data = request.get_json(silent=True) or {}
        return data.get(CSRF_FIELD_NAME)

    return None


def require_csrf() -> None:
    """
    Enforce CSRF on state-changing requests only.
    """
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return

    # If your Cloud Tasks endpoint authenticates via TASKS_SHARED_SECRET, you can skip CSRF there.
    if request.path.startswith("/tasks/"):
        return

    expected = session.get(CSRF_SESSION_KEY)
    provided = _extract_token_from_request()

    if not expected or not provided or not hmac.compare_digest(str(expected), str(provided)):
        abort(400, "CSRF validation failed")