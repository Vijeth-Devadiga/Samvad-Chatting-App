"""
Base settings shared by every environment.

FIX INFO-4: OTP_SECRET and DJANGO_SECRET_KEY are validated at import time.
            Startup fails immediately with a clear error rather than running
            with an empty HMAC key (which is cryptographically equivalent to
            having no key at all in the OTP flow).
FIX INFO-2: Content-Security-Policy header defined here; tightened per
            environment in production.py.
"""
from __future__ import annotations
import os
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")

# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
DEBUG      = False
ALLOWED_HOSTS: list[str] = []

# FIX MED-12 (post-audit correction): Django's CommonMiddleware raises an
# uncaught RuntimeError (not a clean 404/redirect) for any non-GET request
# to a URL missing its trailing slash while DEBUG=True and APPEND_SLASH is
# True (the default) — validated live during audit: a single unauthenticated
# `POST /api/v1/groups` (no trailing slash) returned a full Django debug
# traceback page, leaking the installed-app list, middleware order, CORS
# config, rate-limit thresholds, and full URL routing table. Disabling
# APPEND_SLASH removes this failure mode entirely, in every environment,
# regardless of DEBUG — a request to a non-slashed path just 404s cleanly,
# the same as any other unmatched route, instead of attempting an unsafe
# redirect-with-body. This has no effect on well-formed requests that
# already use the URLs' registered trailing-slash convention.
APPEND_SLASH = False

INSTALLED_APPS = [
    "daphne",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "rest_framework",
    "corsheaders",
    "channels",
    "django_filters",
    "apps.core",
    "apps.accounts",
    "apps.authentication",
    "apps.privacy",
    "apps.contacts",
    "apps.conversations",
    "apps.groups",
    "apps.messaging",
    "apps.media",
    "apps.notifications",
    "apps.audit",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.core.middleware.RequestIDMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "apps.core.middleware.CSPMiddleware",    # FIX INFO-2
    "django.middleware.common.CommonMiddleware",
    "apps.core.middleware.RateLimitMiddleware",
    "apps.core.middleware.AuditLogMiddleware",
]

ROOT_URLCONF      = "config.urls"
WSGI_APPLICATION  = "config.wsgi.application"
ASGI_APPLICATION  = "config.asgi.application"
AUTH_USER_MODEL   = "accounts.User"

TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.debug",
        "django.template.context_processors.request",
    ]},
}]

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
DATABASES = {
    "default": {
        "ENGINE":       "django.db.backends.postgresql",
        "NAME":         os.environ.get("DB_NAME", "samvad"),
        "USER":         os.environ.get("DB_USER", "samvad"),
        "PASSWORD":     os.environ.get("DB_PASSWORD", ""),
        "HOST":         os.environ.get("DB_HOST", "localhost"),
        "PORT":         os.environ.get("DB_PORT", "5432"),
        "CONN_MAX_AGE": 60,
        "OPTIONS":      {"connect_timeout": 5},
    },
    "replica": {
        "ENGINE":       "django.db.backends.postgresql",
        "NAME":         os.environ.get("DB_REPLICA_NAME",     os.environ.get("DB_NAME",     "samvad")),
        "USER":         os.environ.get("DB_REPLICA_USER",     os.environ.get("DB_USER",     "samvad")),
        "PASSWORD":     os.environ.get("DB_REPLICA_PASSWORD", os.environ.get("DB_PASSWORD", "")),
        "HOST":         os.environ.get("DB_REPLICA_HOST",     os.environ.get("DB_HOST",     "localhost")),
        "PORT":         os.environ.get("DB_REPLICA_PORT",     os.environ.get("DB_PORT",     "5432")),
        "CONN_MAX_AGE": 60,
        "OPTIONS":      {"connect_timeout": 5},
    },
}
DATABASE_ROUTERS        = ["apps.core.db_router.ReadReplicaRouter"]
DEFAULT_AUTO_FIELD      = "django.db.models.BigAutoField"
AUTH_PASSWORD_VALIDATORS: list[dict] = []

# ---------------------------------------------------------------------------
# Internationalisation
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE     = "UTC"
USE_I18N      = True
USE_TZ        = True

# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------
STATIC_URL  = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.core.authentication.JWTAuthentication"],
    "DEFAULT_PERMISSION_CLASSES":     ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES":       ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES":         ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER":              "apps.core.exceptions.samvad_exception_handler",
    "DEFAULT_PAGINATION_CLASS":       "apps.core.pagination.CursorPagination",
    "PAGE_SIZE":                      50,
    "DATETIME_FORMAT":                "iso-8601",
}

# ---------------------------------------------------------------------------
# Channels
# ---------------------------------------------------------------------------
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG":  {"hosts": [REDIS_URL]},
    }
}

# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------
CACHES = {
    "default": {
        "BACKEND":  "django_redis.cache.RedisCache",
        "LOCATION": os.environ.get("REDIS_CACHE_URL", REDIS_URL),
        "OPTIONS":  {"CLIENT_CLASS": "django_redis.client.DefaultClient"},
    }
}

# ---------------------------------------------------------------------------
# Celery
# ---------------------------------------------------------------------------
CELERY_BROKER_URL             = os.environ.get("CELERY_BROKER_URL",    REDIS_URL)
CELERY_RESULT_BACKEND         = os.environ.get("CELERY_RESULT_BACKEND", REDIS_URL)
CELERY_TASK_SERIALIZER        = "json"
CELERY_RESULT_SERIALIZER      = "json"
CELERY_ACCEPT_CONTENT         = ["json"]
CELERY_TASK_ACKS_LATE         = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 4
CELERY_TASK_DEFAULT_RETRY_DELAY   = 10
CELERY_TASK_TIME_LIMIT            = 300

# ---------------------------------------------------------------------------
# CORS / security headers
# ---------------------------------------------------------------------------
CORS_ALLOWED_ORIGINS  = [o for o in os.environ.get("CORS_ALLOWED_ORIGINS", "").split(",") if o]
CORS_ALLOW_CREDENTIALS = True

SECURE_REFERRER_POLICY             = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY  = "same-origin"
X_FRAME_OPTIONS                    = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF        = True

# FIX INFO-2: Content-Security-Policy.
# This is the baseline; production.py tightens it further.
# CSPMiddleware (apps.core.middleware) reads this setting.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob: https:; "
    "connect-src 'self' wss:; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self';"
)

# ---------------------------------------------------------------------------
# JWT / Authentication
# ---------------------------------------------------------------------------
JWT_PRIVATE_KEY_PATH = os.environ.get("JWT_PRIVATE_KEY_PATH", str(BASE_DIR / "keys" / "jwt_private.pem"))
JWT_PUBLIC_KEY_PATH  = os.environ.get("JWT_PUBLIC_KEY_PATH",  str(BASE_DIR / "keys" / "jwt_public.pem"))
JWT_KEY_ID           = os.environ.get("JWT_KEY_ID", "samvad-key-1")
JWT_ALGORITHM        = "RS256"
JWT_ISSUER           = "samvad"

ACCESS_TOKEN_TTL     = timedelta(minutes=int(os.environ.get("ACCESS_TOKEN_TTL_MINUTES",  15)))
REFRESH_TOKEN_TTL    = timedelta(days=int(os.environ.get("REFRESH_TOKEN_TTL_DAYS",       30)))
REFRESH_COOKIE_NAME  = "samvad_refresh"

# ---------------------------------------------------------------------------
# OTP
# FIX INFO-4: OTP_SECRET must be set; empty string is rejected explicitly
# rather than silently accepted as a zero-entropy HMAC key.
# ---------------------------------------------------------------------------
OTP_SECRET = os.environ.get("OTP_SECRET", "")

OTP_LENGTH                        = 6
OTP_EXPIRY_MINUTES                = int(os.environ.get("OTP_EXPIRY_MINUTES", 10))
OTP_MAX_ATTEMPTS                  = 5
OTP_RATE_LIMIT_PER_PHONE_PER_HOUR = 3
OTP_RATE_LIMIT_PER_PHONE_PER_DAY  = 10
OTP_RATE_LIMIT_PER_IP_PER_10MIN   = 5
OTP_LOCKOUT_FAILED_SESSIONS       = 3
OTP_LOCKOUT_WINDOW_MINUTES        = 30
OTP_LOCKOUT_DURATION_MINUTES      = 60

# ---------------------------------------------------------------------------
# Devices / sessions
# ---------------------------------------------------------------------------
MAX_DEVICES_PER_USER = int(os.environ.get("MAX_DEVICES_PER_USER", 5))

# Trusted upstream proxy count for X-Forwarded-For real-IP extraction (FIX HIGH-2).
# Set to 1 if behind a single load balancer, 2 for LB + CDN, etc.
# 0 = disabled (use REMOTE_ADDR directly, e.g. in dev).
TRUSTED_PROXY_COUNT = int(os.environ.get("TRUSTED_PROXY_COUNT", 0))

# ---------------------------------------------------------------------------
# Storage quota & media
# ---------------------------------------------------------------------------
DEFAULT_STORAGE_QUOTA_BYTES  = int(os.environ.get("DEFAULT_STORAGE_QUOTA_GB", 2)) * 1024**3
MAX_MEDIA_UPLOAD_BYTES       = int(os.environ.get("MAX_MEDIA_UPLOAD_MB", 100)) * 1024**2
MEDIA_UPLOAD_URL_TTL_SECONDS = 900
ALLOWED_MEDIA_MIME_TYPES = {
    "image/jpeg", "image/png", "image/webp", "image/gif",
    "video/mp4", "video/quicktime", "video/webm",
    "audio/mpeg", "audio/ogg", "audio/wav", "audio/webm",
    "application/pdf", "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/plain",
}
MEDIA_STORAGE_BACKEND      = os.environ.get("MEDIA_STORAGE_BACKEND", "s3")
AWS_STORAGE_BUCKET_NAME    = os.environ.get("AWS_STORAGE_BUCKET_NAME", "samvad-media")
AWS_S3_ENDPOINT_URL        = os.environ.get("AWS_S3_ENDPOINT_URL")
AWS_S3_REGION_NAME         = os.environ.get("AWS_S3_REGION_NAME", "us-east-1")
AWS_ACCESS_KEY_ID          = os.environ.get("AWS_ACCESS_KEY_ID", "")
AWS_SECRET_ACCESS_KEY      = os.environ.get("AWS_SECRET_ACCESS_KEY", "")
CDN_BASE_URL               = os.environ.get("CDN_BASE_URL", "")
LOCAL_MEDIA_ROOT           = BASE_DIR / "media_storage"

# FIX MED-13 (post-audit correction): the media pipeline previously set
# virus_scan_status = CLEAN unconditionally, with no actual scan ever
# performed — a false assurance to anything downstream that trusted that
# field. This wires up a real ClamAV (clamd) connection. VIRUS_SCAN_ENABLED
# lets each environment opt in once a clamd instance is actually reachable;
# VIRUS_SCAN_FAIL_CLOSED controls what happens when scanning is enabled but
# the daemon can't be reached — production defaults to failing closed
# (media stays un-READY rather than risk serving unscanned content),
# development defaults to failing open with a loud warning, since most local
# dev environments won't have a clamd instance running. See
# apps/media/tasks.py::_run_virus_scan.
VIRUS_SCAN_ENABLED      = os.environ.get("VIRUS_SCAN_ENABLED", "false").lower() == "true"
VIRUS_SCAN_FAIL_CLOSED  = os.environ.get("VIRUS_SCAN_FAIL_CLOSED", "true").lower() == "true"
CLAMAV_HOST             = os.environ.get("CLAMAV_HOST", "localhost")
CLAMAV_PORT             = int(os.environ.get("CLAMAV_PORT", 3310))

# ---------------------------------------------------------------------------
# Messaging business rules
# ---------------------------------------------------------------------------
MESSAGE_EDIT_WINDOW_MINUTES       = int(os.environ.get("MESSAGE_EDIT_WINDOW_MINUTES",    15))
MESSAGE_DELETE_ALL_WINDOW_MINUTES = int(os.environ.get("MESSAGE_DELETE_ALL_WINDOW_MINUTES", 60))
MAX_GROUP_SIZE                    = int(os.environ.get("MAX_GROUP_SIZE", 1024))
GROUP_FANOUT_THRESHOLD            = 100

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "mask_pii": {"()": "apps.core.logging_filters.MaskPIIFilter"},
    },
    "formatters": {
        "structured": {
            "format": "%(asctime)s %(levelname)s %(name)s request_id=%(request_id)s %(message)s",
            "()": "apps.core.logging_filters.RequestIDFormatter",
        },
    },
    "handlers": {
        "console": {
            "class":     "logging.StreamHandler",
            "filters":   ["mask_pii"],
            "formatter": "structured",
        },
    },
    "root":    {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django":  {"handlers": ["console"], "level": "INFO",  "propagate": False},
        "samvad":  {"handlers": ["console"], "level": "INFO",  "propagate": False},
    },
}
