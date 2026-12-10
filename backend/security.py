"""Authentication, rate limiting, security headers, and PII redaction utilities."""

from __future__ import annotations

import hmac
import re
import threading
import time
from collections import defaultdict, deque

from fastapi import Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from backend.config import get_settings

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s\-()]{7,16}\d)(?!\d)")


def redact_pii(text: str) -> str:
    """Mask emails and phone numbers before writing diagnostic logs."""
    if not text:
        return ""
    masked = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    masked = _PHONE_RE.sub("[REDACTED_PHONE]", masked)
    return masked


class SlidingWindowTracker:
    """Thread-safe in-memory sliding window counter keyed by client IP."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def check_and_record(
        self, key: str, limit: int, window_seconds: float = 60.0
    ) -> bool:
        """Return True if allowed (and record event), False if rate limit exceeded."""
        if limit <= 0:
            return True
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._events[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def record_only(self, key: str, window_seconds: float = 60.0) -> int:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._events[key]
            while q and q[0] < cutoff:
                q.popleft()
            q.append(now)
            return len(q)

    def count(self, key: str, window_seconds: float = 60.0) -> int:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._events[key]
            while q and q[0] < cutoff:
                q.popleft()
            return len(q)


_GLOBAL_RATE_LIMITER = SlidingWindowTracker()
_ADMIN_FAIL_TRACKER = SlidingWindowTracker()


def _extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


class SecurityAndRateLimitMiddleware(BaseHTTPMiddleware):
    """Adds baseline security headers and enforces API rate limiting."""

    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        if path.startswith("/api/") and path != "/api/health":
            settings = get_settings()
            client_ip = _extract_client_ip(request)
            allowed = _GLOBAL_RATE_LIMITER.check_and_record(
                f"api:{client_ip}", settings.rate_limit_per_minute, 60.0
            )
            if not allowed:
                return JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={
                        "detail": "Too many requests. Please wait a moment and try again."
                    },
                )

        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response


async def verify_admin_key(
    request: Request,
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> str:
    """Verify the Hospital Super-Admin Access Key using constant-time comparison."""
    settings = get_settings()
    configured_secret = settings.admin_secret_key
    if not configured_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Admin portal authentication is not configured (ADMIN_SECRET_KEY missing).",
        )

    client_ip = _extract_client_ip(request)
    if (
        _ADMIN_FAIL_TRACKER.count(f"admin_fail:{client_ip}", 60.0)
        >= settings.admin_auth_max_failures_per_minute
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed admin authentication attempts. Please wait 60 seconds.",
        )

    provided = (x_admin_key or "").strip()
    if not provided and authorization and authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()

    if not provided or not hmac.compare_digest(
        provided.encode("utf-8"), configured_secret.encode("utf-8")
    ):
        _ADMIN_FAIL_TRACKER.record_only(f"admin_fail:{client_ip}", 60.0)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing Hospital Admin Access Key.",
        )

    return "super_admin"
