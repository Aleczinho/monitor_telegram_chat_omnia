"""Dashboard authentication helpers.

Authentication is optional: if credentials are not configured the dashboard is
open (useful for local/dev behind a trusted proxy). When configured it uses HTTP
Basic auth with a constant-time comparison.
"""

from __future__ import annotations

import base64
import hmac
from dataclasses import dataclass

from app.config import Settings

_REALM = "Omnia Dashboard"
COOKIE_NAME = "_omnia_auth"


@dataclass(frozen=True, slots=True)
class AuthResult:
    provided: bool
    valid: bool


def _decode_basic(header_value: str) -> tuple[str, str] | None:
    if not header_value.lower().startswith("basic "):
        return None
    token = header_value[6:].strip()
    try:
        raw = base64.b64decode(token, validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None
    if ":" not in raw:
        return None
    username, password = raw.split(":", 1)
    return username, password


def _credentials_match(settings: Settings, username: str, password: str) -> bool:
    expected_user = settings.dashboard_username or ""
    expected_password = (
        settings.dashboard_password.get_secret_value()
        if settings.dashboard_password is not None
        else ""
    )
    user_ok = hmac.compare_digest(username, expected_user)
    pass_ok = hmac.compare_digest(password, expected_password)
    return user_ok and pass_ok


def check_basic(settings: Settings, header_value: str | None) -> AuthResult:
    """Validate an ``Authorization`` header against the configured credentials."""
    if not settings.dashboard_auth_required():
        return AuthResult(provided=False, valid=True)
    if not header_value:
        return AuthResult(provided=False, valid=False)
    decoded = _decode_basic(header_value)
    if decoded is None:
        return AuthResult(provided=True, valid=False)
    username, password = decoded
    return AuthResult(provided=True, valid=_credentials_match(settings, username, password))


def issue_token(settings: Settings) -> str:
    """Signed cookie value proving a successful Basic auth, for static assets."""
    user = settings.dashboard_username or ""
    secret = (
        settings.dashboard_password.get_secret_value()
        if settings.dashboard_password is not None
        else ""
    )
    signature = hmac.new(secret.encode("utf-8"), f"user:{user}".encode(), "sha256").hexdigest()
    return base64.urlsafe_b64encode(f"{user}:{signature}".encode()).decode("ascii")


def valid_token(settings: Settings, token: str | None) -> bool:
    if not settings.dashboard_auth_required():
        return True
    if not token:
        return False
    try:
        decoded = base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return False
    if ":" not in decoded:
        return False
    user, signature = decoded.rsplit(":", 1)
    user_val = settings.dashboard_username or ""
    secret = (
        settings.dashboard_password.get_secret_value()
        if settings.dashboard_password is not None
        else ""
    )
    expected = hmac.new(secret.encode("utf-8"), f"user:{user_val}".encode(), "sha256").hexdigest()
    return hmac.compare_digest(user, user_val) and hmac.compare_digest(signature, expected)


def challenge_response():
    from starlette.responses import Response

    return Response(
        content="Acesso restrito. Informe usuário e senha do dashboard.",
        status_code=401,
        headers={"WWW-Authenticate": f'Basic realm="{_REALM}"'},
    )
