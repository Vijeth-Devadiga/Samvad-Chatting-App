"""
Regression tests for:
  - F2 (FIX LOW-6): malformed ?limit= query params previously crashed with
    an unhandled ValueError -> 500 instead of a clean 400.
  - F1 / S "LocalUploadView" (FIX HIGH-6): the dev-only local upload
    endpoint previously couldn't receive multipart uploads at all (DRF's
    global parser config is JSONParser-only), and separately accepted any
    key from any authenticated user with no check it corresponded to an
    upload that user actually requested.
"""
from __future__ import annotations
import io
import uuid
import pytest
from django.conf import settings
from django.test import Client, TestCase

from apps.accounts.models import User, UserProfile, Device
from apps.authentication.services import issue_token_pair
from apps.conversations.models import Conversation, ConversationMembership
from apps.conversations.services import send_message
from apps.privacy.models import PrivacySettings


def _ensure_keys():
    from pathlib import Path
    if not Path(settings.JWT_PRIVATE_KEY_PATH).exists():
        from django.core.management import call_command
        call_command("generate_keys")


def _make_user(phone, name):
    user = User.objects.create_user(phone_number=phone, full_name=name, phone_verified=True)
    UserProfile.objects.create(user=user)
    PrivacySettings.objects.create(user=user)
    return user


def _make_authenticated_client(user):
    device = Device.objects.create(user=user, stable_token=uuid.uuid4(), device_name="t", device_type="ios")
    access_token, _ = issue_token_pair(user, device)
    return Client(), access_token


@pytest.mark.django_db
class TestMalformedLimitParamReturnsCleanError(TestCase):
    def setUp(self):
        _ensure_keys()
        self.alice = _make_user("+14155559501", "Alice")
        self.bob = _make_user("+14155559502", "Bob")
        self.client, self.alice_token = _make_authenticated_client(self.alice)

        conv = Conversation.objects.create(type=Conversation.Type.PRIVATE)
        ConversationMembership.objects.create(conversation=conv, user=self.alice)
        ConversationMembership.objects.create(conversation=conv, user=self.bob)
        send_message(conv, self.alice, message_type="text", content="hi", idempotency_key=str(uuid.uuid4()))
        self.conv_id = conv.id

    def _auth(self):
        return {"HTTP_AUTHORIZATION": f"Bearer {self.alice_token}"}

    def test_non_numeric_limit_returns_400_not_500(self):
        resp = self.client.get(f"/api/v1/conversations/{self.conv_id}/messages?limit=abc", **self._auth())
        assert resp.status_code == 400

    def test_negative_limit_returns_400_not_500(self):
        resp = self.client.get(f"/api/v1/conversations/{self.conv_id}/messages?limit=-5", **self._auth())
        assert resp.status_code == 400

    def test_valid_limit_still_works(self):
        resp = self.client.get(f"/api/v1/conversations/{self.conv_id}/messages?limit=10", **self._auth())
        assert resp.status_code == 200

    def test_search_users_malformed_limit_returns_400(self):
        resp = self.client.get("/api/v1/search/users?q=al&limit=xyz", **self._auth())
        assert resp.status_code == 400


@pytest.mark.django_db
class TestLocalUploadViewOwnershipAndParser(TestCase):
    def setUp(self):
        _ensure_keys()
        self.alice = _make_user("+14155559601", "Alice")
        self.bob   = _make_user("+14155559602", "Bob")
        self.alice_client, self.alice_token = _make_authenticated_client(self.alice)
        self.bob_client,   self.bob_token   = _make_authenticated_client(self.bob)

    def _issue_upload_url(self, client, token):
        resp = client.post(
            "/api/v1/media/upload-url",
            data={"file_name": "hello.txt", "mime_type": "text/plain", "file_size": 11},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        assert resp.status_code == 201, resp.content
        return resp.json()["object_key"]

    def test_can_upload_multipart_to_own_issued_key(self):
        """F1: previously always 415'd — DRF's global parser is JSON-only."""
        key = self._issue_upload_url(self.alice_client, self.alice_token)
        resp = self.alice_client.post(
            f"/api/v1/media/local-upload/{key}",
            {"file": io.BytesIO(b"hello world") },
            HTTP_AUTHORIZATION=f"Bearer {self.alice_token}",
        )
        assert resp.status_code == 200, resp.content

    def test_cannot_upload_to_a_key_never_issued(self):
        """
        FIX HIGH-6: previously any authenticated user could write to any
        arbitrary key with no ownership check at all.
        """
        resp = self.alice_client.post(
            "/api/v1/media/local-upload/uploads/totally-made-up-key/exploit.html",
            {"file": io.BytesIO(b"<script>evil</script>")},
            HTTP_AUTHORIZATION=f"Bearer {self.alice_token}",
        )
        assert resp.status_code == 404

    def test_cannot_upload_to_another_users_issued_key(self):
        """
        FIX HIGH-6: the key must belong to a pending upload issued to *this*
        user — Bob must not be able to write to a key Alice issued.
        """
        alice_key = self._issue_upload_url(self.alice_client, self.alice_token)
        resp = self.bob_client.post(
            f"/api/v1/media/local-upload/{alice_key}",
            {"file": io.BytesIO(b"hijacked")},
            HTTP_AUTHORIZATION=f"Bearer {self.bob_token}",
        )
        assert resp.status_code == 404
