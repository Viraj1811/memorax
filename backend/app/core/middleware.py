"""Request correlation, size guardrails, rate limiting, access logging, and security headers."""

from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from app.core.errors import build_error_response
from app.core.logging import request_id_var

logger = logging.getLogger("app.request")

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cache-Control": "no-store",
}

_EXEMPT_RATE_PATHS = frozenset({"/api/v1/health", "/api/v1/ready"})


class RequestContextMiddleware(BaseHTTPMiddleware):
    def __init__(
        self,
        app: ASGIApp,
        *,
        max_request_bytes: int = 1_048_576,
        rate_limit_per_minute: int = 0,
    ) -> None:
        super().__init__(app)
        self._max_request_bytes = max_request_bytes
        self._rate_limit_per_minute = rate_limit_per_minute
        self._rate_lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def _check_rate_limit(self, client_key: str) -> bool:
        if self._rate_limit_per_minute <= 0:
            return True
        now = time.monotonic()
        cutoff = now - 60.0
        with self._rate_lock:
            bucket = self._hits[client_key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= self._rate_limit_per_minute:
                return False
            bucket.append(now)
            return True

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID_PATTERN.fullmatch(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            content_len = request.headers.get("content-length")
            if content_len is not None:
                try:
                    if int(content_len) > self._max_request_bytes:
                        msg = (
                            "Request body exceeds maximum allowed size "
                            f"({self._max_request_bytes} bytes)."
                        )
                        response = build_error_response(413, "payload_too_large", msg)
                        response.headers["X-Request-ID"] = request_id
                        for header, value in _SECURITY_HEADERS.items():
                            response.headers.setdefault(header, value)
                        return response
                except ValueError:
                    pass

            if (
                self._rate_limit_per_minute > 0
                and request.method != "OPTIONS"
                and request.url.path not in _EXEMPT_RATE_PATHS
            ):
                client_host = request.client.host if request.client else "unknown"
                if not self._check_rate_limit(client_host):
                    response = build_error_response(
                        429,
                        "rate_limited",
                        "Too many requests. Please slow down and retry shortly.",
                    )
                    response.headers["Retry-After"] = "60"
                    response.headers["X-Request-ID"] = request_id
                    for header, value in _SECURITY_HEADERS.items():
                        response.headers.setdefault(header, value)
                    return response

            try:
                response = await call_next(request)
            except Exception:
                logger.exception("unhandled_exception")
                response = build_error_response(
                    500, "internal_error", "An unexpected error occurred."
                )
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            response.headers["X-Request-ID"] = request_id
            for header, value in _SECURITY_HEADERS.items():
                response.headers.setdefault(header, value)
            # The query string is deliberately not logged: it may carry secrets.
            logger.info(
                "request_completed",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                },
            )
            return response
        finally:
            request_id_var.reset(token)
