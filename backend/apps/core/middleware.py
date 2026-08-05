"""
Core middleware stack (SRS §3.4.3).

Fixes applied:
  MED-1  — X-Request-ID is validated to UUID4 format before being echoed.
  HIGH-2 — Rate limiter uses user_id (from auth backend) or real IP, not a
            JWT header prefix that is identical for all tokens.
  INFO-8 — AuditLogMiddleware now logs GET requests on sensitive paths too.
"""
from __future__ import annotations

import logging
import re
import threading
import uuid

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse

logger = logging.getLogger("samvad.middleware")

_request_id_local = threading.local()

# FIX MED-1: only accept UUID4 from clients; generate fresh one otherwise.
_UUID4_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


def get_request_id() -> str:
    return getattr(_request_id_local, "request_id", "")


class RequestIDMiddleware:
    """
    Attach a unique request ID to every inbound request.

    FIX MED-1: The client-supplied X-Request-ID is validated to be a UUID4.
    Any other value is discarded and a fresh UUID4 is generated server-side,
    preventing HTTP response-header injection via CRLF in the header value.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        raw = request.headers.get("X-Request-ID", "")
        # Accept only UUID4 format — reject anything with CRLF or unexpected chars.
        if raw and _UUID4_RE.match(raw):
            request_id = raw.lower()
        else:
            request_id = str(uuid.uuid4())

        request.request_id = request_id
        _request_id_local.request_id = request_id

        response = self.get_response(request)
        response["X-Request-ID"] = request_id
        return response


# ---------------------------------------------------------------------------
# Per-endpoint rate limit configuration.
# Format: {url_prefix: (max_requests, window_seconds)}
# ---------------------------------------------------------------------------
_RATE_LIMIT_MAP: dict[str, tuple[int, int]] = {
    "/api/v1/auth/register":        (3,   3600),
    "/api/v1/auth/login":           (5,   600),
    "/api/v1/auth/verify-otp":      (10,  600),
    "/api/v1/auth/token/refresh":   (30,  60),
    "/api/v1/auth/ws-ticket":       (10,  60),   # FIX INFO-5
    "/api/v1/contacts/discover/bulk": (5, 3600),
    "/api/v1/groups/join/":         (20,  600),   # FIX INFO-5: rate-limit invite joins
    "/api/v1/":                     (300, 60),
}


class RateLimitMiddleware:
    """
    Sliding-window rate limiter using atomic Redis INCR + EXPIRE.

    FIX HIGH-2 (corrected): The original fix assumed `request.user` would be
    populated by the time this middleware runs. It never is — DRF's
    JWTAuthentication executes inside the view (APIView.initialize_request),
    which is after every middleware's pre-get_response() code has already
    run, and this project does not install Django's session-based
    AuthenticationMiddleware. As a result the previous "fix" silently
    bucketed every request — authenticated or not — by IP, which was
    validated live during audit (two different authenticated users sharing
    one Redis counter for the same endpoint).
    #
    # The corrected identifier does a lightweight, signature-verified peek
    # at the bearer token (apps.core.authentication.peek_authenticated_user_id)
    # to recover the subject claim before falling back to IP. This is safe:
    # an attacker who can't produce a validly-signed token for a given
    # subject can't cause requests to land in that subject's bucket, and a
    # forged/expired/garbage token simply falls back to IP-based limiting
    # exactly like an unauthenticated request would.

    FIX CRIT-2: The underlying `atomic_rate_limit()` uses a Redis pipeline
    (INCR + EXPIRE in one round-trip) instead of the original
    get_or_set + incr pattern which had a TOCTOU race.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def _get_limit(self, path: str) -> tuple[int, int]:
        for prefix in sorted(_RATE_LIMIT_MAP.keys(), key=len, reverse=True):
            if path.startswith(prefix):
                return _RATE_LIMIT_MAP[prefix]
        return (300, 60)

    def _get_identifier(self, request: HttpRequest) -> str:
        # FIX HIGH-2 (corrected): peek the bearer token ourselves — DRF
        # authentication has not run yet at this point in the request
        # lifecycle, so request.user is never populated here.
        from apps.core.authentication import peek_authenticated_user_id

        user_id = peek_authenticated_user_id(request)
        if user_id:
            return f"uid:{user_id}"

        from apps.core.utils import get_client_ip
        return f"ip:{get_client_ip(request)}"

    def __call__(self, request: HttpRequest) -> HttpResponse:
        max_requests, window_seconds = self._get_limit(request.path)
        identifier = self._get_identifier(request)
        bucket_key = f"rl:{request.path}:{identifier}"

        try:
            from apps.core.utils import atomic_rate_limit
            allowed = atomic_rate_limit(bucket_key, max_requests, window_seconds)
        except Exception:
            logger.error("Rate limit backend unavailable; failing open for %s", request.path)
            return self.get_response(request)

        if not allowed:
            return JsonResponse(
                {
                    "error": {
                        "code": "ERR-RATE-001",
                        "message": "Rate limit exceeded. Please slow down.",
                        "details": {"retry_after_seconds": window_seconds},
                        "request_id": getattr(request, "request_id", ""),
                    }
                },
                status=429,
            )

        return self.get_response(request)


# ---------------------------------------------------------------------------
# Audit Log Middleware
# FIX INFO-8: log security-sensitive GETs (profile enumeration) too.
# ---------------------------------------------------------------------------

_AUDIT_PATHS_WRITE = {"/api/v1/auth/", "/api/v1/users/me", "/api/v1/auth/sessions"}
_AUDIT_PATHS_READ  = {"/api/v1/users/", "/api/v1/search/"}  # FIX INFO-8


class AuditLogMiddleware:
    """
    Write audit log entries for security-relevant requests (SRS §5.4 REQ-SEC-009).

    FIX INFO-8: now also logs GET requests on user profile / search endpoints
    to detect automated enumeration attacks.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        self._maybe_log(request, response)
        return response

    def _maybe_log(self, request: HttpRequest, response: HttpResponse) -> None:
        is_write_path = any(request.path.startswith(p) for p in _AUDIT_PATHS_WRITE)
        is_read_path  = any(request.path.startswith(p) for p in _AUDIT_PATHS_READ)

        if not (is_write_path or is_read_path):
            return

        if is_write_path and request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            if request.method != "GET":
                return
            # For write paths, only log GETs on session list.
            if not request.path.startswith("/api/v1/auth/sessions"):
                return

        # Same root cause as the FIX HIGH-2 correction above: request.user is
        # never populated at middleware time (DRF auth runs later, inside the
        # view), so this previously always logged user_id=None for every
        # authenticated request. Peek the bearer token the same way.
        from apps.core.authentication import peek_authenticated_user_id

        user_id = peek_authenticated_user_id(request)

        try:
            from apps.audit.tasks import write_audit_log
            write_audit_log.delay(
                user_id=user_id,
                event_type=f"{request.method} {request.path}",
                resource_type=None,
                resource_id=None,
                ip_address=request.META.get("REMOTE_ADDR"),
                user_agent=request.headers.get("User-Agent", ""),
                request_id=str(getattr(request, "request_id", "")),
                metadata={"status_code": response.status_code},
            )
        except Exception:
            logger.exception("Failed to enqueue audit log entry.")


# ---------------------------------------------------------------------------
# FIX INFO-2: Content-Security-Policy middleware
# ---------------------------------------------------------------------------

class CSPMiddleware:
    """
    Inject the Content-Security-Policy header on every response.

    The policy string is read from settings.CONTENT_SECURITY_POLICY so it
    can be tightened per environment (base.py sets a permissive default;
    production.py overrides with a stricter policy).
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        response = self.get_response(request)
        csp = getattr(settings, "CONTENT_SECURITY_POLICY", None)
        if csp:
            response["Content-Security-Policy"] = csp
        return response
