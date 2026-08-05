"""
Regression tests for apps/core/middleware.py.

These specifically use Django's test Client (real HTTP requests through the
full middleware stack) rather than calling service/view functions directly,
because the bug these fixes address (S-1 / FIX HIGH-2 in the audit report)
is exactly the class of bug that a service-layer or DRF-test-client-style
test cannot catch: request.user is not populated by the time
RateLimitMiddleware/AuditLogMiddleware run, and DRF's test client machinery
doesn't reproduce that timing gap the way a real deployed server does.
"""
from __future__ import annotations
import uuid
import pytest
from django.conf import settings
from django.core.cache import cache
from django.test import Client, TestCase

from apps.accounts.models import User, UserProfile, Device
from apps.authentication.services import issue_token_pair
from apps.privacy.models import PrivacySettings


def _ensure_keys():
    from pathlib import Path
    if not Path(settings.JWT_PRIVATE_KEY_PATH).exists():
        from django.core.management import call_command
        call_command("generate_keys")


def _make_authenticated_user(phone, name):
    user = User.objects.create_user(phone_number=phone, full_name=name, phone_verified=True)
    UserProfile.objects.create(user=user)
    PrivacySettings.objects.create(user=user)
    device = Device.objects.create(
        user=user, stable_token=uuid.uuid4(), device_name="test", device_type="ios",
    )
    access_token, _ = issue_token_pair(user, device)
    return user, access_token


@pytest.mark.django_db
class TestRateLimitMiddlewareUserBucketing(TestCase):
    """
    FIX HIGH-2 (post-audit correction): per-user rate limiting was validated
    live during audit to always fall back to IP-based bucketing, because
    request.user is never populated at the point Django middleware runs.
    """

    def setUp(self):
        _ensure_keys()
        cache.clear()
        self.client = Client()
        self.alice, self.alice_token = _make_authenticated_user("+14155559001", "Alice")
        self.bob, self.bob_token = _make_authenticated_user("+14155559002", "Bob")

    def test_authenticated_request_is_bucketed_by_user_not_ip(self):
        self.client.get(
            "/api/v1/users/me", HTTP_AUTHORIZATION=f"Bearer {self.alice_token}"
        )
        # The corrected identifier must produce a uid: bucket for a request
        # carrying a valid access token — not an ip: bucket.
        assert cache.get(f"rl:/api/v1/users/me:uid:{self.alice.id}") is not None
        assert cache.get("rl:/api/v1/users/me:ip:127.0.0.1") is None

    def test_two_authenticated_users_get_independent_buckets(self):
        """
        This is the exact scenario validated live during audit: two
        different authenticated users hitting the same endpoint from the
        same source IP previously shared a single counter. They must not,
        after the fix.
        """
        self.client.get("/api/v1/users/me", HTTP_AUTHORIZATION=f"Bearer {self.alice_token}")
        self.client.get("/api/v1/users/me", HTTP_AUTHORIZATION=f"Bearer {self.bob_token}")

        alice_count = cache.get(f"rl:/api/v1/users/me:uid:{self.alice.id}")
        bob_count   = cache.get(f"rl:/api/v1/users/me:uid:{self.bob.id}")

        assert alice_count == 1
        assert bob_count == 1

    def test_unauthenticated_request_still_falls_back_to_ip(self):
        self.client.get("/health/live")
        assert cache.get("rl:/health/live:ip:127.0.0.1") is not None

    def test_garbage_bearer_token_falls_back_to_ip_not_crash(self):
        self.client.get(
            "/api/v1/users/me", HTTP_AUTHORIZATION="Bearer not-a-real-jwt"
        )
        # Must not raise, and must not be attributed to any uid: bucket.
        assert cache.get("rl:/api/v1/users/me:ip:127.0.0.1") is not None


@pytest.mark.django_db
class TestAuditLogMiddlewareUserAttribution(TestCase):
    """
    Same root cause as TestRateLimitMiddlewareUserBucketing above —
    AuditLogMiddleware had the identical bug and previously always recorded
    user_id=None for authenticated requests.
    """

    def setUp(self):
        _ensure_keys()
        from django.conf import settings as dj_settings
        dj_settings.CELERY_TASK_ALWAYS_EAGER = True
        self.client = Client()
        self.alice, self.alice_token = _make_authenticated_user("+14155559003", "Alice")

    def test_audit_log_records_correct_user_id_for_authenticated_write(self):
        from apps.audit.models import AuditLog

        self.client.patch(
            "/api/v1/users/me",
            data={"about": "hi"},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.alice_token}",
        )
        entry = AuditLog.objects.filter(event_type__contains="/api/v1/users/me").order_by("-id").first()
        assert entry is not None
        assert entry.user_id == self.alice.id
