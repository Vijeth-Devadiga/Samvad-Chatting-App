"""
Development settings — never use in production.

FIX INFO-3: CORS_ALLOW_ALL_ORIGINS is scoped to development only and
            explicitly commented so developers understand the risk of
            accidentally carrying this into production.
"""
from datetime import timedelta
import os
from .base import *  # noqa: F401, F403

SECRET_KEY = "dev-insecure-key-change-before-production-!!!!"  # noqa: S105
DEBUG      = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "0.0.0.0", "testserver", "api"]

DATABASES["default"].update({"USER": "postgres", "PASSWORD": "postgres"})  # noqa: F405
DATABASES["replica"].update({"USER": "postgres", "PASSWORD": "postgres"})  # noqa: F405

OTP_SECRET         = "dev-otp-secret-change-before-production-!!!!"  # noqa: S105
OTP_CONSOLE_OUTPUT = True   # Print OTPs to console instead of sending SMS
MEDIA_STORAGE_BACKEND = "local"

# FIX INFO-3: Allow all origins in development only.
# WARNING: Never set CORS_ALLOW_ALL_ORIGINS in production.py.
CORS_ALLOW_ALL_ORIGINS = True

ACCESS_TOKEN_TTL  = timedelta(minutes=60)
DATABASE_ROUTERS  = []   # Disable replica routing in dev (single DB instance)

JWT_PRIVATE_KEY_PATH = os.environ.get(
    "JWT_PRIVATE_KEY_PATH", str(__import__("pathlib").Path(__file__).resolve().parent.parent.parent / "keys" / "jwt_private.pem")
)
JWT_PUBLIC_KEY_PATH = os.environ.get(
    "JWT_PUBLIC_KEY_PATH", str(__import__("pathlib").Path(__file__).resolve().parent.parent.parent / "keys" / "jwt_public.pem")
)

TRUSTED_PROXY_COUNT = 0   # No proxy in dev — use REMOTE_ADDR directly

LOGGING["root"]["level"] = "DEBUG"  # noqa: F405
