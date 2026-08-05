"""
Regression tests for the block-enforcement fixes (S-2 / FIX HIGH-7,
FIX HIGH-8) and the has_blocked_me serializer fix (F3 / FIX MED-9).

Both block-bypass issues were validated live during audit with two real
accounts: a user blocked by another could still (a) be discovered by full
name via bulk contact discovery, and (b) self-join any group the blocker
owned via that group's invite link.
"""
from __future__ import annotations
import hashlib
import uuid
import pytest
from django.conf import settings
from django.test import Client, TestCase

from apps.accounts.models import User, UserProfile, Device
from apps.authentication.serializers import serialize_user_profile
from apps.authentication.services import issue_token_pair
from apps.contacts.models import Block
from apps.groups.models import Group
from apps.conversations.models import Conversation, ConversationMembership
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
    from django.test import Client
    device = Device.objects.create(user=user, stable_token=uuid.uuid4(), device_name="t", device_type="ios")
    access_token, _ = issue_token_pair(user, device)
    client = Client()
    return client, access_token


@pytest.mark.django_db
class TestLoginRegistrationStatusTradeoff(TestCase):
    """
    D1 (QA pass): /auth/login reveals registration status by design
    (404 for unregistered vs 200 for registered) -- an attempted fix that
    made both cases return 200 was found, live, to break new-user
    registration entirely, because the login page's branch into the
    name-collection step depends structurally on that exact 404. Reverted;
    see qa_report.md for the full writeup and the properly-scoped fix
    (collect the name after OTP verification instead of before) recommended
    for a future dedicated pass. This test documents the current,
    intentional behavior plus the defensive safety net in complete_login().
    """

    def setUp(self):
        _ensure_keys()
        self.registered = _make_user("+14155570601", "Registered User")

    def test_login_404_for_unregistered_phone(self):
        client = Client()
        r = client.post(
            "/api/v1/auth/login",
            data={"phone_number": "+14155579999"},
            content_type="application/json",
        )
        assert r.status_code == 404

    def test_login_200_for_registered_phone(self):
        client = Client()
        r = client.post(
            "/api/v1/auth/login",
            data={"phone_number": "+14155570601"},
            content_type="application/json",
        )
        assert r.status_code == 200

    def test_complete_login_defensive_guard_for_deleted_account(self):
        """TOCTOU safety net: account deleted between initiate and complete."""
        from apps.authentication.services import initiate_login, complete_login
        from apps.core.exceptions import UserNotFoundError

        otp_request = initiate_login("+14155570601", "127.0.0.1")
        self.registered.is_active = False
        self.registered.save(update_fields=["is_active"])

        with pytest.raises(UserNotFoundError):
            complete_login(
                otp_request,
                {"stable_token": "11111111-1111-4111-8111-111111111111", "device_name": "d", "device_type": "web"},
                "127.0.0.1",
            )


@pytest.mark.django_db
class TestHasBlockedMeSerializer(TestCase):
    """FIX MED-9: has_blocked_me was hardcoded False and never computed."""

    def setUp(self):
        self.alice = _make_user("+14155559101", "Alice")
        self.bob   = _make_user("+14155559102", "Bob")

    def test_has_blocked_me_reflects_real_block(self):
        Block.objects.create(blocker=self.bob, blocked=self.alice)

        data = serialize_user_profile(
            self.bob, viewer=self.alice,
            visibility={"last_seen": True, "profile_photo": True, "about": True, "online_status": True},
        )
        assert data["has_blocked_me"] is True
        assert data["is_blocked_by_me"] is False

    def test_has_blocked_me_false_when_no_block(self):
        data = serialize_user_profile(
            self.bob, viewer=self.alice,
            visibility={"last_seen": True, "profile_photo": True, "about": True, "online_status": True},
        )
        assert data["has_blocked_me"] is False


@pytest.mark.django_db
class TestRefreshRotationBlacklistsCorrectAccessToken(TestCase):
    """
    FIX MED-10 (post-audit correction): rotate_refresh_token() previously
    blacklisted the refresh token's own jti under the mistaken belief that
    was the paired access token's jti — validated live: an access token
    issued before a refresh rotation remained fully valid and usable after
    the rotation completed, contrary to the code's stated intent.
    """

    def setUp(self):
        _ensure_keys()
        self.alice = _make_user("+14155559401", "Alice")

    def test_pre_rotation_access_token_is_blacklisted_after_rotation(self):
        from apps.authentication.services import issue_token_pair, rotate_refresh_token
        from apps.core.authentication import decode_token, is_token_blacklisted

        device = Device.objects.create(user=self.alice, stable_token=uuid.uuid4(), device_name="t", device_type="ios")
        old_access, old_refresh = issue_token_pair(self.alice, device)

        old_access_jti = decode_token(old_access)["jti"]
        assert not is_token_blacklisted(old_access_jti)

        rotate_refresh_token(old_refresh, ip="127.0.0.1")

        assert is_token_blacklisted(old_access_jti), (
            "the access token issued alongside the rotated refresh token "
            "must be blacklisted immediately after rotation"
        )


@pytest.mark.django_db
class TestBulkDiscoverRespectsBlocks(TestCase):
    """
    FIX HIGH-7: BulkDiscoverView previously matched against every active,
    phone-verified user with no Block filtering — validated live: a user
    blocked by the target could still discover their full_name + user_id.
    """

    def setUp(self):
        _ensure_keys()
        self.alice = _make_user("+14155559201", "Alice")
        self.bob   = _make_user("+14155559202", "Bob Victim")
        self.client, self.alice_token = _make_authenticated_client(self.alice)

    def _discover(self, phone: str):
        phone_hash = hashlib.sha256(phone.encode()).hexdigest()
        return self.client.post(
            "/api/v1/contacts/discover/bulk",
            data={"hashed_phone_numbers": [phone_hash]},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.alice_token}",
        )

    def test_discoverable_when_not_blocked(self):
        resp = self._discover(self.bob.phone_number)
        assert resp.json()["count"] == 1

    def test_not_discoverable_when_target_blocked_requester(self):
        Block.objects.create(blocker=self.bob, blocked=self.alice)
        resp = self._discover(self.bob.phone_number)
        assert resp.json()["count"] == 0

    def test_not_discoverable_when_requester_blocked_target(self):
        Block.objects.create(blocker=self.alice, blocked=self.bob)
        resp = self._discover(self.bob.phone_number)
        assert resp.json()["count"] == 0


@pytest.mark.django_db
class TestGroupInviteJoinRespectsBlocks(TestCase):
    """
    FIX HIGH-8: GroupJoinByInviteView previously performed no Block check at
    all — validated live: a user blocked by the group's creator could still
    self-join via a shared invite link.
    """

    def setUp(self):
        _ensure_keys()
        self.alice = _make_user("+14155559301", "Alice")
        self.bob   = _make_user("+14155559302", "Bob")
        self.client, self.alice_token = _make_authenticated_client(self.alice)

        conv = Conversation.objects.create(type=Conversation.Type.GROUP)
        self.group = Group.objects.create(conversation=conv, name="Bob's Group", created_by=self.bob)
        ConversationMembership.objects.create(conversation=conv, user=self.bob, role=ConversationMembership.Role.OWNER)
        self.group.generate_invite_token()

    def _join(self):
        return self.client.post(
            f"/api/v1/groups/join/{self.group.invite_link_token}",
            HTTP_AUTHORIZATION=f"Bearer {self.alice_token}",
        )

    def test_can_join_when_not_blocked(self):
        resp = self._join()
        assert resp.status_code == 200
        assert ConversationMembership.objects.filter(
            conversation=self.group.conversation, user=self.alice, is_active=True
        ).exists()

    def test_cannot_join_when_creator_blocked_joiner(self):
        Block.objects.create(blocker=self.bob, blocked=self.alice)
        resp = self._join()
        assert resp.status_code >= 400
        assert not ConversationMembership.objects.filter(
            conversation=self.group.conversation, user=self.alice
        ).exists()

    def test_cannot_join_when_joiner_blocked_creator(self):
        Block.objects.create(blocker=self.alice, blocked=self.bob)
        resp = self._join()
        assert resp.status_code >= 400
        assert not ConversationMembership.objects.filter(
            conversation=self.group.conversation, user=self.alice
        ).exists()
