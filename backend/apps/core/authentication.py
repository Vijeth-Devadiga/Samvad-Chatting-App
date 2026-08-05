"""
JWT authentication backend (SRS §5.2).

Fixes applied:
  LOW-4  — Public/private keys are now cached in Redis (TTL 1 hour) rather
            than in module-scope globals, so key rotation only requires a
            cache flush instead of a full process restart.
  HIGH-3 — Every authenticate() call now checks a per-user revocation
            timestamp stored in Redis. When an entire token family is revoked
            (theft detection), this timestamp is set so all previously issued
            access tokens for that user are instantly invalidated — even ones
            that are not yet in the per-JTI blacklist.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

import jwt
from django.conf import settings
from django.core.cache import cache
from rest_framework.authentication import BaseAuthentication
from rest_framework.request import Request

logger = logging.getLogger("samvad.auth")

# Cache key constants
_PUB_KEY_CACHE  = "jwt:public_key"
_PRIV_KEY_CACHE = "jwt:private_key"
_KEY_CACHE_TTL  = 3600   # 1 hour — flush to pick up rotated keys without restart


def _read_file(path: str) -> str:
    with open(path) as fh:
        return fh.read()


def get_public_key() -> str:
    """
    FIX LOW-4: Return the RS256 public key, cached in Redis for 1 hour.
    Flush `jwt:public_key` from Redis to pick up a rotated key without
    restarting any process.
    """
    key = cache.get(_PUB_KEY_CACHE)
    if not key:
        key = _read_file(settings.JWT_PUBLIC_KEY_PATH)
        cache.set(_PUB_KEY_CACHE, key, timeout=_KEY_CACHE_TTL)
    return key


def get_private_key() -> str:
    """
    FIX LOW-4: Return the RS256 private key, cached in Redis for 1 hour.
    """
    key = cache.get(_PRIV_KEY_CACHE)
    if not key:
        key = _read_file(settings.JWT_PRIVATE_KEY_PATH)
        cache.set(_PRIV_KEY_CACHE, key, timeout=_KEY_CACHE_TTL)
    return key


def generate_access_token(user_id: str, device_id: str, jti: str) -> str:
    """Issue an RS256-signed access JWT."""
    now = datetime.now(tz=timezone.utc)
    payload = {
        "sub":       str(user_id),
        "jti":       str(jti),
        "iat":       int(now.timestamp()),
        "exp":       int((now + settings.ACCESS_TOKEN_TTL).timestamp()),
        "device_id": str(device_id),
        "type":      "access",
        "iss":       settings.JWT_ISSUER,
    }
    return jwt.encode(
        payload,
        get_private_key(),
        algorithm=settings.JWT_ALGORITHM,
        headers={"kid": settings.JWT_KEY_ID},
    )


def generate_refresh_token(user_id: str, device_id: str, jti: str) -> str:
    """Issue an RS256-signed refresh JWT (stored in HttpOnly cookie)."""
    now = datetime.now(tz=timezone.utc)
    payload = {
        "sub":       str(user_id),
        "jti":       str(jti),
        "iat":       int(now.timestamp()),
        "exp":       int((now + settings.REFRESH_TOKEN_TTL).timestamp()),
        "device_id": str(device_id),
        "type":      "refresh",
        "iss":       settings.JWT_ISSUER,
    }
    return jwt.encode(
        payload,
        get_private_key(),
        algorithm=settings.JWT_ALGORITHM,
        headers={"kid": settings.JWT_KEY_ID},
    )


def decode_token(token: str) -> dict:
    """Decode and validate a JWT. Raises jwt.PyJWTError subclasses on failure."""
    return jwt.decode(
        token,
        get_public_key(),
        algorithms=[settings.JWT_ALGORITHM],
        issuer=settings.JWT_ISSUER,
        options={"require": ["sub", "jti", "exp", "iat", "type"]},
    )


# ---------------------------------------------------------------------------
# Per-JTI blacklist (individual token revocation — logout, session revoke)
# ---------------------------------------------------------------------------

def is_token_blacklisted(jti: str) -> bool:
    return cache.get(f"token:blacklist:{jti}") is not None


def blacklist_token(jti: str, ttl_seconds: int) -> None:
    cache.set(f"token:blacklist:{jti}", "1", timeout=ttl_seconds)


# ---------------------------------------------------------------------------
# FIX HIGH-3: Per-user revocation timestamp
#
# When an entire token family is revoked (theft detection in rotate_refresh_token),
# we write a timestamp here. authenticate() rejects any access token issued
# *before* this timestamp, instantly invalidating all outstanding access tokens
# for that user without needing to enumerate their JTIs.
# ---------------------------------------------------------------------------

_USER_REVOKED_AT_TTL = int(settings.ACCESS_TOKEN_TTL.total_seconds()) + 60


def set_user_revoked_at(user_id: str, revoked_at_ts: float) -> None:
    """
    Record the timestamp at which all tokens for *user_id* were revoked.
    Access tokens issued before this time will be rejected on the next request.
    TTL is ACCESS_TOKEN_TTL + 60s so the key auto-cleans after all valid tokens expire.
    """
    cache.set(f"user:revoked_at:{user_id}", revoked_at_ts, timeout=_USER_REVOKED_AT_TTL)


def get_user_revoked_at(user_id: str) -> float | None:
    """Return the revocation timestamp for *user_id*, or None if not revoked."""
    return cache.get(f"user:revoked_at:{user_id}")


# ---------------------------------------------------------------------------
# DRF authentication class
# ---------------------------------------------------------------------------

class JWTAuthentication(BaseAuthentication):
    """
    DRF authentication class — validates Bearer token on every request.

    FIX HIGH-3: Checks the per-user revocation timestamp in addition to the
    per-JTI blacklist, so family revocations take effect instantly.
    """

    def authenticate(self, request: Request):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return None

        token = auth_header[7:]
        if not token:
            return None

        try:
            payload = decode_token(token)
        except jwt.ExpiredSignatureError:
            from apps.core.exceptions import TokenExpiredError
            raise TokenExpiredError()
        except jwt.PyJWTError as exc:
            logger.debug("JWT decode failure: %s", exc)
            from apps.core.exceptions import TokenRevokedError
            raise TokenRevokedError()

        if payload.get("type") != "access":
            from apps.core.exceptions import TokenRevokedError
            raise TokenRevokedError()

        # Per-JTI blacklist check (individual logout / session revoke).
        if is_token_blacklisted(payload["jti"]):
            from apps.core.exceptions import TokenRevokedError
            raise TokenRevokedError()

        # FIX HIGH-3: Per-user family revocation check.
        user_id = payload["sub"]
        revoked_at = get_user_revoked_at(user_id)
        if revoked_at is not None:
            token_iat = payload.get("iat", 0)
            if token_iat <= revoked_at:
                from apps.core.exceptions import TokenRevokedError
                raise TokenRevokedError()

        from apps.accounts.models import User
        try:
            user = User.objects.select_related("profile", "privacy_settings").get(
                id=user_id, is_active=True
            )
        except User.DoesNotExist:
            from apps.core.exceptions import TokenRevokedError
            raise TokenRevokedError()

        if user.is_platform_banned:
            from apps.core.exceptions import AccountBannedError
            raise AccountBannedError()

        request.auth_payload = payload
        return (user, payload)

    def authenticate_header(self, request: Request) -> str:
        return "Bearer"


# ---------------------------------------------------------------------------
# FIX HIGH-2 (re-opened / corrected): identity peek for middleware.
#
# Django middleware (RateLimitMiddleware, AuditLogMiddleware) runs *before*
# DRF's JWTAuthentication ever executes — DRF authentication happens inside
# APIView.initialize_request(), which is called by the view itself, i.e.
# after every middleware's pre-get_response() code has already run. That
# means `request.user` is never populated at the point ordinary Django
# middleware inspects it (this project does not install
# django.contrib.auth.middleware.AuthenticationMiddleware, and even if it
# did, that middleware only understands session auth, not JWT).
#
# The previous fix assumed `request.user` would be available and silently
# fell back to per-IP bucketing for every request, authenticated or not —
# defeating the point of per-user rate limiting and per-user audit
# attribution. This function does a lightweight, *signature-verified* peek
# at the bearer token to recover the subject claim for identification
# purposes only. It deliberately does NOT check the blacklist, per-user
# revocation, or account-banned status — those remain DRF's job at
# authorization time. Getting this wrong only ever picks the wrong rate-limit
# bucket or audit-log attribution; it never grants access to anything.
# ---------------------------------------------------------------------------

def peek_authenticated_user_id(request) -> str | None:
    """
    Best-effort, signature-verified extraction of the JWT subject (user id)
    from the request's Authorization header, safe to call from middleware
    that runs before DRF authentication. Returns None on any failure
    (missing header, malformed/expired/invalid-signature token, wrong token
    type) rather than raising — callers should treat None as "fall back to
    IP-based identification".
    """
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None

    token = auth_header[7:]
    if not token:
        return None

    try:
        payload = decode_token(token)
    except jwt.PyJWTError:
        return None

    if payload.get("type") != "access":
        return None

    user_id = payload.get("sub")
    return str(user_id) if user_id else None
