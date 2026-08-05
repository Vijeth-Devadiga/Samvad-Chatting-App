"""
Regression tests for backend endpoints added during the QA pass to close
frontend/backend API-contract gaps discovered via a systematic cross-check
of every frontend API call against the real Django urls.py (see
qa_report.md, "Integration Defects" section, D2-D6).

Each of these existed in the frontend's API client from day one, calling a
method/path the backend never implemented -- these are not new features,
they're completions of features the frontend already shipped UI for.
"""
from __future__ import annotations
import uuid
import pytest
from django.conf import settings
from django.test import Client, TestCase

from apps.accounts.models import User, UserProfile, Device
from apps.authentication.services import issue_token_pair
from apps.contacts.models import Contact
from apps.conversations.models import Conversation, ConversationMembership
from apps.conversations.services import send_message
from apps.groups.models import Group
from apps.notifications.models import Notification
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
class TestContactNicknamePatch(TestCase):
    """FIX QA-D2: PATCH /contacts/{user_id} was never implemented (405)."""

    def setUp(self):
        _ensure_keys()
        self.alice = _make_user("+14155570001", "Alice")
        self.bob = _make_user("+14155570002", "Bob")
        self.client, self.token = _make_authenticated_client(self.alice)
        Contact.objects.create(owner=self.alice, contact_user=self.bob, nickname="Bobby")

    def _auth(self):
        return {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}

    def test_patch_updates_nickname(self):
        resp = self.client.patch(
            f"/api/v1/contacts/{self.bob.id}", data={"nickname": "Robert"},
            content_type="application/json", **self._auth(),
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["nickname"] == "Robert"
        assert Contact.objects.get(owner=self.alice, contact_user=self.bob).nickname == "Robert"

    def test_patch_nickname_is_sanitized(self):
        resp = self.client.patch(
            f"/api/v1/contacts/{self.bob.id}", data={"nickname": "<script>alert(1)</script>"},
            content_type="application/json", **self._auth(),
        )
        assert resp.status_code == 200
        assert "<script>" not in resp.json()["nickname"]

    def test_patch_nonexistent_contact_404(self):
        stranger = _make_user("+14155570003", "Stranger")
        resp = self.client.patch(
            f"/api/v1/contacts/{stranger.id}", data={"nickname": "x"},
            content_type="application/json", **self._auth(),
        )
        assert resp.status_code == 404

    def test_patch_null_nickname_clears_it(self):
        resp = self.client.patch(
            f"/api/v1/contacts/{self.bob.id}", data={"nickname": None},
            content_type="application/json", **self._auth(),
        )
        assert resp.status_code == 200
        assert resp.json()["nickname"] is None


@pytest.mark.django_db
class TestReactionDelete(TestCase):
    """FIX QA-D3: DELETE on the reactions endpoint was never implemented."""

    def setUp(self):
        _ensure_keys()
        self.alice = _make_user("+14155570101", "Alice")
        self.bob = _make_user("+14155570102", "Bob")
        self.client, self.token = _make_authenticated_client(self.alice)
        conv = Conversation.objects.create(type=Conversation.Type.PRIVATE)
        ConversationMembership.objects.create(conversation=conv, user=self.alice)
        ConversationMembership.objects.create(conversation=conv, user=self.bob)
        self.msg = send_message(conv, self.bob, message_type="text", content="hi", idempotency_key=str(uuid.uuid4()))
        self.conv_id = conv.id

    def _auth(self):
        return {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}

    def test_delete_removes_own_reaction(self):
        self.client.post(
            f"/api/v1/conversations/{self.conv_id}/messages/{self.msg.id}/reactions",
            data={"emoji": "👍"}, content_type="application/json", **self._auth(),
        )
        resp = self.client.delete(
            f"/api/v1/conversations/{self.conv_id}/messages/{self.msg.id}/reactions", **self._auth(),
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["action"] == "removed"

    def test_delete_with_no_existing_reaction_is_a_clean_noop(self):
        resp = self.client.delete(
            f"/api/v1/conversations/{self.conv_id}/messages/{self.msg.id}/reactions", **self._auth(),
        )
        assert resp.status_code == 200
        assert resp.json()["action"] == "noop"

    def test_delete_requires_membership(self):
        stranger = _make_user("+14155570103", "Stranger")
        stranger_client, stranger_token = _make_authenticated_client(stranger)
        resp = stranger_client.delete(
            f"/api/v1/conversations/{self.conv_id}/messages/{self.msg.id}/reactions",
            HTTP_AUTHORIZATION=f"Bearer {stranger_token}",
        )
        assert resp.status_code in (403, 404)


@pytest.mark.django_db
class TestGroupDissolve(TestCase):
    """FIX QA-D4: DELETE /groups/{id} (dissolve) was never implemented."""

    def setUp(self):
        _ensure_keys()
        self.owner = _make_user("+14155570201", "Owner")
        self.member = _make_user("+14155570202", "Member")
        self.owner_client, self.owner_token = _make_authenticated_client(self.owner)
        self.member_client, self.member_token = _make_authenticated_client(self.member)

        conv = Conversation.objects.create(type=Conversation.Type.GROUP)
        self.group = Group.objects.create(conversation=conv, name="G", created_by=self.owner)
        ConversationMembership.objects.create(conversation=conv, user=self.owner, role=ConversationMembership.Role.OWNER)
        ConversationMembership.objects.create(conversation=conv, user=self.member, role=ConversationMembership.Role.MEMBER)
        self.group.generate_invite_token()
        self.conv_id = conv.id

    def test_owner_can_dissolve_group(self):
        resp = self.owner_client.delete(
            f"/api/v1/groups/{self.conv_id}", HTTP_AUTHORIZATION=f"Bearer {self.owner_token}",
        )
        assert resp.status_code == 204, resp.content
        assert not ConversationMembership.objects.filter(conversation_id=self.conv_id, is_active=True).exists()
        self.group.refresh_from_db()
        assert self.group.invite_link_active is False

    def test_member_cannot_dissolve_group(self):
        resp = self.member_client.delete(
            f"/api/v1/groups/{self.conv_id}", HTTP_AUTHORIZATION=f"Bearer {self.member_token}",
        )
        assert resp.status_code == 403
        assert ConversationMembership.objects.filter(
            conversation_id=self.conv_id, user=self.member, is_active=True
        ).exists()


@pytest.mark.django_db
class TestGroupInvitePreview(TestCase):
    """FIX QA-D5: GET on the invite-join endpoint (preview) was never implemented."""

    def setUp(self):
        _ensure_keys()
        self.owner = _make_user("+14155570301", "Owner")
        self.viewer = _make_user("+14155570302", "Viewer")
        self.viewer_client, self.viewer_token = _make_authenticated_client(self.viewer)

        conv = Conversation.objects.create(type=Conversation.Type.GROUP)
        self.group = Group.objects.create(conversation=conv, name="Previewable Group", created_by=self.owner)
        ConversationMembership.objects.create(conversation=conv, user=self.owner, role=ConversationMembership.Role.OWNER)
        self.group.generate_invite_token()

    def test_get_previews_without_joining(self):
        resp = self.viewer_client.get(
            f"/api/v1/groups/join/{self.group.invite_link_token}",
            HTTP_AUTHORIZATION=f"Bearer {self.viewer_token}",
        )
        assert resp.status_code == 200, resp.content
        assert resp.json()["name"] == "Previewable Group"
        # Previewing must not create a membership.
        assert not ConversationMembership.objects.filter(
            conversation=self.group.conversation, user=self.viewer
        ).exists()

    def test_get_invalid_token_404(self):
        resp = self.viewer_client.get(
            "/api/v1/groups/join/not-a-real-token",
            HTTP_AUTHORIZATION=f"Bearer {self.viewer_token}",
        )
        assert resp.status_code == 400  # InvalidInviteLinkError -> 400, matching POST join's existing convention


@pytest.mark.django_db
class TestNotificationDelete(TestCase):
    """FIX QA-D6: DELETE /notifications/{id} was never implemented (route didn't exist)."""

    def setUp(self):
        _ensure_keys()
        self.alice = _make_user("+14155570401", "Alice")
        self.bob = _make_user("+14155570402", "Bob")
        self.client, self.token = _make_authenticated_client(self.alice)
        self.notif = Notification.objects.create(
            recipient=self.alice, type="message", title="New message", body="hi",
        )

    def _auth(self):
        return {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}

    def test_delete_own_notification(self):
        resp = self.client.delete(f"/api/v1/notifications/{self.notif.id}", **self._auth())
        assert resp.status_code == 204
        assert not Notification.objects.filter(id=self.notif.id).exists()

    def test_cannot_delete_another_users_notification(self):
        bob_client, bob_token = _make_authenticated_client(self.bob)
        resp = bob_client.delete(
            f"/api/v1/notifications/{self.notif.id}", HTTP_AUTHORIZATION=f"Bearer {bob_token}",
        )
        assert resp.status_code == 404
        assert Notification.objects.filter(id=self.notif.id).exists()

    def test_delete_nonexistent_notification_404(self):
        resp = self.client.delete(f"/api/v1/notifications/{uuid.uuid4()}", **self._auth())
        assert resp.status_code == 404


@pytest.mark.django_db
class TestGroupCreationMemberIds(TestCase):
    """
    FIX QA-D40 (critical): GroupCreateView previously read
    "participant_ids" from the request body, but the frontend (and the
    sibling add-members endpoint) both use "member_ids" -- creating a
    group with initial members via the real UI always silently produced a
    group containing only the creator, with no error surfaced anywhere.
    """

    def setUp(self):
        _ensure_keys()
        self.owner = _make_user("+14155570501", "Owner")
        self.friend = _make_user("+14155570502", "Friend")
        self.client, self.token = _make_authenticated_client(self.owner)

    def test_member_ids_are_actually_added_at_creation(self):
        resp = self.client.post(
            "/api/v1/groups/",
            data={"name": "Test Group", "member_ids": [str(self.friend.id)]},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
        )
        assert resp.status_code == 201, resp.content
        group_id = resp.json()["id"]

        from apps.conversations.models import ConversationMembership
        assert ConversationMembership.objects.filter(
            conversation_id=group_id, user=self.friend, is_active=True
        ).exists(), "the friend passed in member_ids must actually be a member"
