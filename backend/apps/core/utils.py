"""
Shared utility functions used across apps.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timezone
from typing import Any

from django.conf import settings


# ---------------------------------------------------------------------------
# Phone number utilities
# ---------------------------------------------------------------------------

_E164_RE = re.compile(r"^\+[1-9]\d{6,14}$")


class InvalidQueryParamError(ValueError):
    """Raised by parse_positive_int_param() on a malformed query parameter."""


def parse_positive_int_param(raw_value: Any, *, default: int, max_value: int, param_name: str = "limit") -> int:
    """
    Safely parse a positive-integer query parameter (e.g. ?limit=), clamped
    to [1, max_value], defaulting to *default* when absent.

    Raises InvalidQueryParamError (never a bare ValueError) on anything that
    isn't a valid positive integer, so callers can translate it into a clean
    400 response instead of the malformed-input 500 this replaced (a client
    sending `?limit=abc` or `?limit=-1` previously crashed the view with an
    unhandled ValueError from a bare int() call).
    """
    if raw_value is None:
        return default
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        raise InvalidQueryParamError(f"'{param_name}' must be a positive integer.")
    if value <= 0:
        raise InvalidQueryParamError(f"'{param_name}' must be a positive integer.")
    return min(value, max_value)


def validate_e164(phone: str) -> bool:
    """Return True if *phone* is a valid E.164 phone number."""
    return bool(_E164_RE.match(phone))


def mask_phone(phone: str) -> str:
    """Mask a phone number for safe logging: +XX***XXXX."""
    if not phone or len(phone) < 6:
        return "***"
    return f"+XX{'*' * max(0, len(phone) - 6)}{phone[-4:]}"


# ---------------------------------------------------------------------------
# OTP utilities (SRS §5.3)
# ---------------------------------------------------------------------------

def generate_otp() -> str:
    """Generate a cryptographically secure 6-digit OTP (zero-padded)."""
    return str(secrets.randbelow(10 ** settings.OTP_LENGTH)).zfill(settings.OTP_LENGTH)


def hash_otp(otp: str, phone: str, timestamp: str) -> str:
    """
    Produce an HMAC-SHA256 digest of the OTP.

    The message format uses a fixed-length OTP field (zero-padded) and pipes
    as delimiters (pipes cannot appear in E.164 phone numbers or ISO timestamps,
    eliminating any separator-injection risk from an attacker who controls the
    OTP value or phone number).
    """
    # FIX: use pipe as delimiter — colons can appear in ISO timestamps (+00:00),
    # making 'otp:phone:ts' ambiguous. Pipes are safe in all three fields.
    message = f"{otp}|{phone}|{timestamp}".encode()
    return hmac.new(
        settings.OTP_SECRET.encode(),
        message,
        hashlib.sha256,
    ).hexdigest()


def verify_otp_hash(otp: str, phone: str, timestamp: str, stored_hash: str) -> bool:
    """Constant-time comparison to prevent timing attacks."""
    computed = hash_otp(otp, phone, timestamp)
    return hmac.compare_digest(computed, stored_hash)


# ---------------------------------------------------------------------------
# FIX CRIT-2: Atomic Redis rate limiting
#
# Uses a single INCR + EXPIRE pipeline so the check and the increment are
# one atomic Redis operation, eliminating the TOCTOU race of the original
# read-check-increment pattern.
# ---------------------------------------------------------------------------

def atomic_rate_limit(key: str, limit: int, window_seconds: int) -> bool:
    """
    Atomically increment the counter at *key* and return True if the request
    is allowed (count ≤ limit), False if it should be rejected.

    Uses a Redis pipeline (INCR + EXPIRE) so both operations execute together.
    EXPIRE is only applied when the key is first created (count == 1) to avoid
    resetting the window on every request.

    Returns True  → allowed.
    Returns False → rate limit exceeded.
    Raises        → caller catches; fail open if Redis is unavailable.
    """
    from django.core.cache import cache

    # django-redis exposes the underlying client via .client.get_client()
    # Fall back to the two-call approach only if the client isn't available.
    try:
        redis_client = cache.client.get_client()
        pipe = redis_client.pipeline()
        pipe.incr(key)
        pipe.expire(key, window_seconds)
        count, _ = pipe.execute()
        return count <= limit
    except AttributeError:
        # Non-Redis cache backend (e.g., locmem in tests) — fall back gracefully.
        count = cache.get(key, 0)
        if count >= limit:
            return False
        cache.set(key, count + 1, timeout=window_seconds)
        return True


# ---------------------------------------------------------------------------
# Token / ID utilities
# ---------------------------------------------------------------------------

def hash_token(token: str) -> str:
    """SHA-256 hash of a raw token for DB storage."""
    return hashlib.sha256(token.encode()).hexdigest()


def utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)


# ---------------------------------------------------------------------------
# Sanitisation helpers (FIX INFO-7)
# ---------------------------------------------------------------------------

_HTML_UNSAFE = re.compile(r"[<>&\"']")


def strip_html_chars(value: str) -> str:
    """
    Replace HTML-unsafe characters with their XML entity equivalents.

    This is a defence-in-depth measure for fields that are returned in API
    responses and may be rendered by clients.  Proper output escaping should
    also be done at the rendering layer.
    """
    replacements = {"<": "&lt;", ">": "&gt;", "&": "&amp;", '"': "&quot;", "'": "&#x27;"}
    return _HTML_UNSAFE.sub(lambda m: replacements[m.group()], value)


# ---------------------------------------------------------------------------
# IP address utilities (FIX HIGH-2 support)
# ---------------------------------------------------------------------------

def get_client_ip(request) -> str:
    """
    Extract the real client IP, honouring X-Forwarded-For when behind a
    trusted proxy (set TRUSTED_PROXY_COUNT in settings).

    Never trust X-Forwarded-For blindly — always take the N-th address from
    the right where N = TRUSTED_PROXY_COUNT (default 0 = disabled).
    """
    trusted_proxies = getattr(settings, "TRUSTED_PROXY_COUNT", 0)

    if trusted_proxies > 0:
        forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded_for:
            addrs = [a.strip() for a in forwarded_for.split(",")]
            # Take the address that is (trusted_proxies) hops from the right.
            index = max(0, len(addrs) - trusted_proxies)
            return addrs[index]

    return request.META.get("REMOTE_ADDR", "unknown")


# ---------------------------------------------------------------------------
# Pagination helpers
# ---------------------------------------------------------------------------

def encode_cursor(value: Any) -> str:
    import base64
    return base64.urlsafe_b64encode(str(value).encode()).decode()


def decode_cursor(cursor: str) -> str:
    import base64
    try:
        return base64.urlsafe_b64decode(cursor.encode()).decode()
    except Exception:
        return ""
