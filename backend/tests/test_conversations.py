"""
Unit tests for conversations and messaging — covering all CRIT/MED fixes.
"""
import uuid
import pytest
from django.test import TestCase
from django.conf import settings
from apps.accounts.models import User, UserProfile, Device
from apps.privacy.models import PrivacySettings


def _ensure_keys():
    from pathlib import Path
    if not Path(settings.JWT_PRIVATE_KEY_PATH).exists():
        from django.core.management import call_command
        call_command("generate_keys")


def _make_user(phone, name):
    u = User.objects.create_user(phone_number=phone, full_name=name, phone_verified=True)
    UserProfile.objects.create(user=u)
    PrivacySettings.objects.create(user=u)
    return u


@pytest.mark.django_db
class TestPrivateConversations(TestCase):
    def setUp(self):
        _ensure_keys()
        self.alice = _make_user("+14155550010", "Alice")
        self.bob   = _make_user("+14155550011", "Bob")

    def test_create_idempotent(self):
        from apps.conversations.services import get_or_create_private_conversation
        c1, cr1 = get_or_create_private_conversation(self.alice, self.bob)
        c2, cr2 = get_or_create_private_conversation(self.alice, self.bob)
        assert cr1 is True and cr2 is False
        assert c1.id == c2.id

    def test_self_conversation_raises(self):
        from apps.conversations.services import get_or_create_private_conversation
        from apps.core.exceptions import SelfActionError
        with pytest.raises(SelfActionError):
            get_or_create_private_conversation(self.alice, self.alice)

    def test_block_prevents_conversation(self):
        from apps.contacts.models import Block
        from apps.conversations.services import get_or_create_private_conversation
        from apps.core.exceptions import UserBlockedError
        Block.objects.create(blocker=self.alice, blocked=self.bob)
        with pytest.raises(UserBlockedError):
            get_or_create_private_conversation(self.alice, self.bob)


@pytest.mark.django_db
class TestMessageSend(TestCase):
    def setUp(self):
        _ensure_keys()
        self.alice = _make_user("+14155550020", "Alice")
        self.bob   = _make_user("+14155550021", "Bob")
        from apps.conversations.services import get_or_create_private_conversation
        self.conv, _ = get_or_create_private_conversation(self.alice, self.bob)

    def test_send_text_message(self):
        from apps.conversations.services import send_message
        from apps.messaging.models import MessageDelivery
        msg = send_message(self.conv, self.alice, "text", "Hello Bob!", "idem-001")
        assert msg.lamport_clock >= 1
        assert MessageDelivery.objects.filter(message=msg, recipient=self.bob).exists()

    def test_idempotency_key_deduplication(self):
        from apps.conversations.services import send_message
        from apps.core.exceptions import DuplicateIdempotencyKeyError
        send_message(self.conv, self.alice, "text", "Hello!", "idem-dupe")
        with pytest.raises(DuplicateIdempotencyKeyError):
            send_message(self.conv, self.alice, "text", "Hello!", "idem-dupe")

    def test_lamport_clock_monotonic(self):
        """FIX MED-3: Lamport clock is a column, incremented atomically."""
        from apps.conversations.services import send_message
        msgs   = [send_message(self.conv, self.alice, "text", f"M{i}", f"lc-{i}") for i in range(5)]
        clocks = [m.lamport_clock for m in msgs]
        assert clocks == sorted(clocks)
        assert len(set(clocks)) == len(clocks)

    def test_content_length_limit(self):
        """FIX MED-2: Content exceeding MAX_CONTENT_BYTES is rejected."""
        from apps.conversations.services import send_message
        from rest_framework.exceptions import ValidationError
        oversized = "x" * 65_001
        with pytest.raises(ValidationError):
            send_message(self.conv, self.alice, "text", oversized, "idem-big")

    def test_metadata_size_limit(self):
        """FIX MED-2: Metadata exceeding MAX_METADATA_BYTES is rejected."""
        from apps.conversations.services import send_message
        from rest_framework.exceptions import ValidationError
        big_meta = {"location": "x" * 5000}
        with pytest.raises(ValidationError):
            send_message(self.conv, self.alice, "text", "ok", "idem-meta", metadata=big_meta)

    def test_metadata_key_whitelist(self):
        """FIX MED-2: Non-whitelisted metadata keys are stripped."""
        from apps.conversations.services import send_message
        msg = send_message(
            self.conv, self.alice, "text", "ok", "idem-wl",
            metadata={"location": "NYC", "evil_key": "injected"},
        )
        assert "evil_key" not in (msg.metadata or {})
        assert "location" in (msg.metadata or {})

    def test_edit_within_window(self):
        from apps.conversations.services import send_message, edit_message
        msg = send_message(self.conv, self.alice, "text", "Original", "idem-edit")
        edited = edit_message(str(msg.id), self.alice, "Edited!")
        assert edited.content == "Edited!" and edited.edited_at is not None

    def test_delete_for_everyone(self):
        from apps.conversations.services import send_message, delete_message
        msg = send_message(self.conv, self.alice, "text", "Del me", "idem-del")
        delete_message(str(msg.id), self.alice, for_everyone=True)
        msg.refresh_from_db()
        assert msg.deleted_for_all is True and msg.content is None

    def test_personal_delete_not_visible_to_others(self):
        """FIX MED-7: Personal (local) delete must not flip deleted_for_all."""
        from apps.conversations.services import send_message, delete_message
        msg = send_message(self.conv, self.alice, "text", "Private del", "idem-pdel")
        delete_message(str(msg.id), self.alice, for_everyone=False)
        msg.refresh_from_db()
        assert msg.deleted_for_all is False
        assert msg.deleted_at is not None

    def test_reaction_toggle(self):
        from apps.conversations.services import send_message, toggle_reaction
        msg    = send_message(self.conv, self.alice, "text", "React!", "idem-react")
        result = toggle_reaction(str(msg.id), self.bob, "👍")
        assert result["action"] == "added"
        result2 = toggle_reaction(str(msg.id), self.bob, "👍")
        assert result2["action"] == "removed"


@pytest.mark.django_db
class TestReadReceipts(TestCase):
    def setUp(self):
        _ensure_keys()
        self.alice = _make_user("+14155550030", "Alice")
        self.bob   = _make_user("+14155550031", "Bob")
        self.carol = _make_user("+14155550032", "Carol")
        from apps.conversations.services import get_or_create_private_conversation
        self.conv, _ = get_or_create_private_conversation(self.alice, self.bob)

    def test_mark_messages_read(self):
        from apps.conversations.services import send_message, mark_messages_read
        from apps.messaging.models import MessageDelivery
        m1 = send_message(self.conv, self.alice, "text", "M1", "idem-r1")
        m2 = send_message(self.conv, self.alice, "text", "M2", "idem-r2")
        count = mark_messages_read(str(self.conv.id), self.bob, str(m2.id))
        assert count == 2
        assert all(
            d.status == "read"
            for d in MessageDelivery.objects.filter(message__in=[m1, m2], recipient=self.bob)
        )

    def test_mark_read_requires_membership(self):
        """FIX CRIT-3: Non-member cannot mark messages as read."""
        from apps.conversations.services import send_message, mark_messages_read
        from apps.core.exceptions import NotConversationMemberError
        msg = send_message(self.conv, self.alice, "text", "M", "idem-idor")
        with pytest.raises(NotConversationMemberError):
            mark_messages_read(str(self.conv.id), self.carol, str(msg.id))


@pytest.mark.django_db
class TestMessageFromStrangers(TestCase):
    """FIX CRIT-4: message_from_strangers=block is enforced on send."""

    def setUp(self):
        _ensure_keys()
        self.alice  = _make_user("+14155550040", "Alice")
        self.carol  = _make_user("+14155550041", "Carol")
        # Carol blocks messages from strangers
        carol_ps    = self.carol.privacy_settings
        carol_ps.message_from_strangers = "block"
        carol_ps.save()
        from apps.conversations.services import get_or_create_private_conversation
        # Temporarily allow for conversation creation, then set block
        from apps.privacy.models import PrivacySettings
        carol_ps.message_from_strangers = "allow"
        carol_ps.save()
        self.conv, _ = get_or_create_private_conversation(self.alice, self.carol)
        carol_ps.message_from_strangers = "block"
        carol_ps.save()

    def test_stranger_blocked_from_sending(self):
        from apps.conversations.services import send_message
        from apps.core.exceptions import UserBlockedError
        with pytest.raises(UserBlockedError):
            send_message(self.conv, self.alice, "text", "Hi Carol!", "idem-str")

    def test_contact_can_still_send(self):
        """Contact relationship bypasses message_from_strangers=block."""
        from apps.contacts.models import Contact
        from apps.conversations.services import send_message
        Contact.objects.create(owner=self.carol, contact_user=self.alice)
        msg = send_message(self.conv, self.alice, "text", "Hi Carol!", "idem-cnt")
        assert msg.id is not None


@pytest.mark.django_db
class TestDisappearingTTLValidation(TestCase):
    """FIX LOW-5: Only whitelisted TTL values accepted."""

    def setUp(self):
        _ensure_keys()
        self.alice = _make_user("+14155550050", "Alice")
        self.bob   = _make_user("+14155550051", "Bob")
        from apps.conversations.services import get_or_create_private_conversation
        self.conv, _ = get_or_create_private_conversation(self.alice, self.bob)

    def test_valid_ttl_accepted(self):
        from apps.conversations.services import VALID_DISAPPEARING_TTLS
        from apps.conversations.models import ConversationMembership
        m = ConversationMembership.objects.get(conversation=self.conv, user=self.alice)
        m.disappearing_ttl_seconds = 3600
        m.save()
        m.refresh_from_db()
        assert m.disappearing_ttl_seconds == 3600

    def test_invalid_ttl_rejected_via_api(self):
        """Invalid TTL value returns 400 via the view layer."""
        from rest_framework.test import APIClient
        _ensure_keys()
        from apps.authentication.services import issue_token_pair
        device = Device.objects.create(
            user=self.alice, stable_token=uuid.uuid4(),
            device_name="Test", device_type="web",
        )
        access_token, _ = issue_token_pair(self.alice, device)
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token}")
        resp = client.patch(
            f"/api/v1/conversations/{self.conv.id}/settings",
            {"disappearing_ttl_seconds": 9999},
            format="json",
        )
        assert resp.status_code == 400
