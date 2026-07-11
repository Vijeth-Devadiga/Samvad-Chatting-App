"""
Health check endpoints (SRS §24.6) and JWKS endpoint (SRS §5.2.1).
"""
from __future__ import annotations

import base64
import json
import logging

from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from django.conf import settings
from django.core.cache import cache
from django.db import connections
from django.http import JsonResponse
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

logger = logging.getLogger("samvad.health")


class HealthLiveView(APIView):
    """GET /health/live — basic liveness probe (process alive, no dependencies)."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return JsonResponse({"status": "ok"}, status=200)


class HealthReadyView(APIView):
    """
    GET /health/ready — readiness probe.

    Checks that PostgreSQL and Redis are reachable.
    Returns 503 if either dependency is unavailable.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        checks: dict[str, str] = {}
        ok = True

        # PostgreSQL
        try:
            conn = connections["default"]
            conn.ensure_connection()
            conn.cursor().execute("SELECT 1")
            checks["postgres"] = "ok"
        except Exception as exc:
            logger.error("Health check: postgres unavailable: %s", exc)
            checks["postgres"] = "unavailable"
            ok = False

        # Redis
        try:
            cache.set("_health", "1", timeout=5)
            val = cache.get("_health")
            if val != "1":
                raise RuntimeError("Unexpected value")
            checks["redis"] = "ok"
        except Exception as exc:
            logger.error("Health check: redis unavailable: %s", exc)
            checks["redis"] = "unavailable"
            ok = False

        status = 200 if ok else 503
        return JsonResponse({"status": "ready" if ok else "degraded", "checks": checks}, status=status)


def _int_to_base64url(n: int) -> str:
    """Convert a Python integer to a Base64URL-encoded bytes string (no padding)."""
    byte_length = (n.bit_length() + 7) // 8
    return base64.urlsafe_b64encode(n.to_bytes(byte_length, "big")).rstrip(b"=").decode()


class JWKSView(APIView):
    """
    GET /api/v1/auth/.well-known/jwks.json

    Returns the current RS256 public key in JWK format so clients (and any
    other services) can verify access tokens without contacting the API.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        try:
            with open(settings.JWT_PUBLIC_KEY_PATH, "rb") as fh:
                pub_key = load_pem_public_key(fh.read())

            pub_numbers = pub_key.public_key().public_numbers() if hasattr(pub_key, "public_key") else pub_key.public_numbers()

            jwk = {
                "kty": "RSA",
                "use": "sig",
                "alg": "RS256",
                "kid": settings.JWT_KEY_ID,
                "n": _int_to_base64url(pub_numbers.n),
                "e": _int_to_base64url(pub_numbers.e),
            }
            return JsonResponse({"keys": [jwk]})
        except FileNotFoundError:
            return JsonResponse({"error": "Public key not yet configured."}, status=503)
