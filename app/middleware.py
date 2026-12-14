"""App-level middleware: request correlation and security hardening.

Kept explicit instead of pulling a framework dependency. Both have no
downstream dependencies and are easy to test.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attaches a request id per request and publishes it via logs.

    The id is read from ``X-Request-Id`` when present (so a gateway can
    correlate), otherwise generates a fresh one. Kept on ``request.state``
    so endpoints can reuse it without reparsing headers.
    """

    def __init__(self, app, header_name: str = "X-Request-Id") -> None:
        super().__init__(app)
        self._header_name = header_name.lower()

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = request.headers.get(self._header_name) or str(uuid.uuid4())
        request.state.request_id = request_id

        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000

        response.headers.setdefault(self._header_name, request_id)
        response.headers.setdefault("X-Request-Duration-Ms", f"{elapsed_ms:.1f}")
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Baseline security headers for the API and worker HTTP surfaces."""

    _HEADERS = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
    }
    # Only enforced on non-HTML responses; a strict CSP would break the
    # interactive API docs (Swagger UI / ReDoc) served by FastAPI.
    _API_CSP = "default-src 'none'"

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        response = await call_next(request)
        for name, value in self._HEADERS.items():
            response.headers.setdefault(name, value)
        content_type = response.headers.get("content-type", "")
        if "text/html" not in content_type.lower():
            response.headers.setdefault("Content-Security-Policy", self._API_CSP)
        else:
            # HTML pages (API docs, dashboard) may use inline styles/scripts.
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; frame-ancestors 'none'",
            )
        return response
