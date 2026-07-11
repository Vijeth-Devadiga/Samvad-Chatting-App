"""
Production settings.

FIX INFO-1: ALLOWED_HOSTS is now validated at startup — the server refuses to
            start if it is empty, preventing accidental deployment with
            ALLOWED_HOSTS=[] (which would pass HOST header validation for any
            value on some configurations).
FIX INFO-2: CSP is tightened further in production.
FIX INFO-3: CORS_ALLOW_ALL_ORIGINS is never set in production.
FIX INFO-4: Both DJANGO_SECRET_KEY and OTP_SECRET are required at startup.
"""
import os
from .base import *  # noqa: F401, F403

# ---------------------------------------------------------------------------
# FIX INFO-4: Fail fast on missing secrets.
# ---------------------------------------------------------------------------
if not SECRET_KEY:  # noqa: F405
    raise RuntimeError(
        "DJANGO_SECRET_KEY environment variable must be set in production. "
        "Generate with: python -c \"import secrets; print(secrets.token_hex(50))\""
    )

if not OTP_SECRET:  # noqa: F405
    raise RuntimeError(
        "OTP_SECRET environment variable must be set in production. "
        "Generate with: python -c \"import secrets; print(secrets.token_hex(32))\""
    )

# ---------------------------------------------------------------------------
# FIX INFO-1: Require ALLOWED_HOSTS.
# ---------------------------------------------------------------------------
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "").split(",") if h.strip()]
if not ALLOWED_HOSTS:
    raise RuntimeError(
        "ALLOWED_HOSTS environment variable must be set in production. "
        "Example: ALLOWED_HOSTS=api.samvad.app,www.samvad.app"
    )

DEBUG = False

# ---------------------------------------------------------------------------
# HTTPS enforcement
# ---------------------------------------------------------------------------
SECURE_SSL_REDIRECT             = True
SECURE_HSTS_SECONDS             = 31_536_000
SECURE_HSTS_INCLUDE_SUBDOMAINS  = True
SECURE_HSTS_PRELOAD             = True
SESSION_COOKIE_SECURE           = True
CSRF_COOKIE_SECURE              = True
SECURE_BROWSER_XSS_FILTER       = True

# ---------------------------------------------------------------------------
# FIX INFO-2: Tighter CSP for production.
# Named CDN host replaces the broad https: source for images.
# ---------------------------------------------------------------------------
CDN_HOST = os.environ.get("CDN_BASE_URL", "").rstrip("/")
CONTENT_SECURITY_POLICY = (
    "default-src 'none'; "
    f"img-src 'self' data: blob: {CDN_HOST}; "
    "connect-src 'self' wss:; "
    "frame-ancestors 'none'; "
    "base-uri 'none'; "
    "form-action 'none';"
)

# ---------------------------------------------------------------------------
# FIX INFO-3: No wildcard CORS in production.
# ---------------------------------------------------------------------------
# CORS_ALLOW_ALL_ORIGINS is intentionally NOT set here.
# CORS_ALLOWED_ORIGINS is inherited from base.py (reads CORS_ALLOWED_ORIGINS env var).
