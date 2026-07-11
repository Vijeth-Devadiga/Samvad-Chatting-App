"""Test settings — optimised for speed and isolation."""
from datetime import timedelta
from .base import *  # noqa: F401, F403

SECRET_KEY = "test-secret-key-not-for-production"  # noqa: S105
DEBUG      = True
ALLOWED_HOSTS = ["*", "testserver"]

DATABASES["default"].update({"USER": "postgres", "PASSWORD": "postgres"})  # noqa: F405
DATABASES["replica"] = DATABASES["default"]   # noqa: F405
DATABASE_ROUTERS     = []   # Disable router; use only default in tests

OTP_SECRET         = "test-otp-secret-32-chars-exactly!!"  # noqa: S105
OTP_CONSOLE_OUTPUT = True
MEDIA_STORAGE_BACKEND = "local"

ACCESS_TOKEN_TTL  = timedelta(minutes=15)
REFRESH_TOKEN_TTL = timedelta(days=1)
TRUSTED_PROXY_COUNT = 0

CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
CACHES         = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

CELERY_TASK_ALWAYS_EAGER    = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_URL           = "memory://"
CELERY_RESULT_BACKEND       = "cache+memory://"

LOGGING["root"]["level"] = "WARNING"  # noqa: F405
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
