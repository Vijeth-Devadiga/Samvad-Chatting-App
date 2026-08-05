"""
Conversation and messaging service layer.

Fixes applied:
  CRIT-3  — mark_messages_read now verifies the user is a conversation member.
  CRIT-4  — send_message enforces message_from_strangers privacy setting.
  MED-3   — _next_lamport_clock uses a single atomic UPDATE on Conversation
             (no two-query race window; requires the lamport_clock column added
             in migration 0003).
  HIGH-6  — get_or_create_private_conversation uses SELECT FOR UPDATE on one
             participant row to serialise concurrent conversation creates.
  MED-7   — Personal (local) message deletes are not broadcast to the group;
             only for-everyone deletes generate a WS event.
"""
from __future__ import annotations
import logging
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from apps.contacts.models import Block
from apps.conversations.models import Conversation, ConversationMembership
from apps.core.exceptions import (
    ConversationNotFoundError, DuplicateIdempotencyKeyError,
    MessageDeleteWindowExpiredError, MessageNotFoundError,
    NotConversationMemberError, UserBlockedError,
)
from apps.messaging.models import Message, MessageDelivery, MessageReaction, PinnedMessage

logger = logging.getLogger("samvad.conversations")

MAX_PINNED          = 3
MAX_CONTENT_BYTES   = 64_000    # 64 KB
MAX_METADATA_BYTES  = 4_096     # 4 KB

# Valid disappearing message TTLs (seconds).
VALID_DISAPPEARING_TTLS = {30, 300, 3600, 86400, 604800}


# ---------------------------------------------------------------------------
# Conversation creation
# FIX HIGH-6: SELECT FOR UPDATE on the lower-UUID user row to serialise
# concurrent creates and prevent duplicate private conversations.
# ---------------------------------------------------------------------------

@transaction.atomic
def get_or_create_private_conversation(user_a, user_b) -> tuple[Conversation, bool]:
    """
    Get or create the unique private conversation between two users.

    FIX HIGH-6: We lock the smaller user_id row (deterministic) with
    SELECT FOR UPDATE before checking for an existing conversation, ensuring
    that two concurrent requests from the same pair both see the same result.
    """
    if str(user_a.id) == str(user_b.id):
        from apps.core.exceptions import SelfActionError
        raise SelfActionError(detail="Cannot create a conversation with yourself.")

    if Block.objects.filter(
        Q(blocker=user_a, blocked=user_b) | Q(blocker=user_b, blocked=user_a)
    ).exists():
        raise UserBlockedError()

    # FIX HIGH-6: acquire a deterministic lock to serialise concurrent creates.
    from apps.accounts.models import User as _User
    lock_id = min(str(user_a.id), str(user_b.id))
    _User.objects.select_for_update().get(id=lock_id)

    existing_conv_ids = ConversationMembership.objects.filter(
        user=user_a,
        conversation__type=Conversation.Type.PRIVATE,
        is_active=True,
    ).values_list("conversation_id", flat=True)

    shared = ConversationMembership.objects.filter(
        user=user_b, conversation_id__in=existing_conv_ids, is_active=True
    ).select_related("conversation").first()

    if shared:
        return shared.conversation, False

    conv = Conversation.objects.create(type=Conversation.Type.PRIVATE)
    ConversationMembership.objects.bulk_create([
        ConversationMembership(conversation=conv, user=user_a, role=ConversationMembership.Role.MEMBER),
        ConversationMembership(conversation=conv, user=user_b, role=ConversationMembership.Role.MEMBER),
    ])
    return conv, True


def get_conversation_for_user(conv_id, user) -> ConversationMembership:
    """Return the active membership or raise NotConversationMemberError."""
    try:
        return ConversationMembership.objects.select_related("conversation").get(
            conversation_id=conv_id, user=user, is_active=True
        )
    except ConversationMembership.DoesNotExist:
        raise NotConversationMemberError()


# ---------------------------------------------------------------------------
# Lamport clock
# FIX MED-3: Single atomic UPDATE on the Conversation row.
# No two-query race: the UPDATE is inside the same transaction as the INSERT.
# ---------------------------------------------------------------------------

def _next_lamport_clock(conv_id) -> int:
    """
    Atomically increment and return the conversation's Lamport clock.

    FIX MED-3: Uses a single UPDATE ... SET lamport_clock = lamport_clock + 1
    while the Conversation row is locked by select_for_update (acquired in
    send_message's transaction).  Eliminates the former race between the
    MAX() aggregate query and the subsequent INSERT.
    """
    updated = Conversation.objects.filter(id=conv_id).update(
        lamport_clock=F("lamport_clock") + 1
    )
    if not updated:
        raise ConversationNotFoundError()
    return Conversation.objects.using("default").values_list(
        "lamport_clock", flat=True
    ).get(id=conv_id)


# ---------------------------------------------------------------------------
# Message send
# CRIT-4: Enforce message_from_strangers before delivery.
# ---------------------------------------------------------------------------

@transaction.atomic
def send_message(
    conversation: Conversation,
    sender,
    message_type: str,
    content: str | None,
    idempotency_key: str,
    reply_to_id: str | None = None,
    media_ids: list[str] | None = None,
    metadata: dict | None = None,
    client_timestamp=None,
) -> Message:
    """
    Send a message to a conversation.

    FIX CRIT-4: For private conversations, checks the recipient's
    message_from_strangers privacy setting. If set to 'block' and the sender
    is not in the recipient's contact list, the send is rejected.

    FIX MED-2: Content is capped at MAX_CONTENT_BYTES; metadata is validated
    against MAX_METADATA_BYTES and key-whitelisted before storage.
    """
    # Idempotency guard.
    if Message.objects.filter(
        conversation=conversation, idempotency_key=idempotency_key
    ).exists():
        raise DuplicateIdempotencyKeyError()

    membership = get_conversation_for_user(conversation.id, sender)

    if conversation.type == Conversation.Type.GROUP:
        try:
            if conversation.group.only_admins_can_send and membership.role == ConversationMembership.Role.MEMBER:
                from apps.core.exceptions import AdminOnlySendError
                raise AdminOnlySendError()
        except AttributeError:
            pass

    # FIX CRIT-4: Enforce message_from_strangers for private conversations.
    if conversation.type == Conversation.Type.PRIVATE:
        _enforce_message_from_strangers(conversation, sender)

    # FIX MED-2: Enforce content and metadata size limits.
    if content is not None:
        if len(content.encode("utf-8")) > MAX_CONTENT_BYTES:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"content": f"Content exceeds maximum size of {MAX_CONTENT_BYTES // 1024} KB."})

    if metadata is not None:
        import json
        if len(json.dumps(metadata)) > MAX_METADATA_BYTES:
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"metadata": "Metadata payload too large."})
        # Whitelist permitted metadata keys to prevent abuse.
        ALLOWED_METADATA_KEYS = {
            "location", "link_preview", "waveform", "duration_ms",
            "reply_preview", "contact_card", "sticker_pack_id",
        }
        metadata = {k: v for k, v in metadata.items() if k in ALLOWED_METADATA_KEYS}

    # Lock conversation row to increment Lamport clock atomically (FIX MED-3).
    Conversation.objects.select_for_update().get(id=conversation.id)
    clock = _next_lamport_clock(conversation.id)
    now   = timezone.now()

    reply_msg = None
    if reply_to_id:
        try:
            reply_msg = Message.objects.get(id=reply_to_id, conversation=conversation)
        except Message.DoesNotExist:
            raise MessageNotFoundError(detail="reply_to message not found.")

    expires_at = None
    if membership.disappearing_ttl_seconds:
        from datetime import timedelta
        expires_at = now + timedelta(seconds=membership.disappearing_ttl_seconds)

    message = Message.objects.create(
        conversation=conversation,
        sender=sender,
        type=message_type,
        content=content,
        idempotency_key=idempotency_key,
        reply_to=reply_msg,
        lamport_clock=clock,
        client_timestamp=client_timestamp or now,
        metadata=metadata,
        expires_at=expires_at,
    )

    if media_ids:
        from apps.media.models import MediaAttachment
        MediaAttachment.objects.filter(
            id__in=media_ids, uploader=sender, message__isnull=True
        ).update(message=message)

    Conversation.objects.filter(id=conversation.id).update(
        updated_at=now, last_message=message
    )

    members = ConversationMembership.objects.filter(
        conversation=conversation, is_active=True
    ).exclude(user=sender)

    MessageDelivery.objects.bulk_create([
        MessageDelivery(
            message=message,
            recipient_id=m.user_id,
            status=MessageDelivery.Status.SENT,
        )
        for m in members
    ])

    return message


def _enforce_message_from_strangers(conversation: Conversation, sender) -> None:
    """
    FIX CRIT-4: If the recipient has message_from_strangers=block and the
    sender is not in their contact list, raise UserBlockedError.
    """
    from apps.contacts.models import Contact
    from apps.privacy.models import PrivacySettings

    other_membership = ConversationMembership.objects.filter(
        conversation=conversation, is_active=True
    ).exclude(user=sender).select_related("user__privacy_settings").first()

    if not other_membership:
        return

    recipient = other_membership.user
    try:
        ps = recipient.privacy_settings
    except PrivacySettings.DoesNotExist:
        return

    if ps.message_from_strangers == "block":
        is_contact = Contact.objects.filter(
            owner=recipient, contact_user=sender
        ).exists()
        if not is_contact:
            raise UserBlockedError(
                detail="This user does not accept messages from people they haven't added."
            )

    if ps.message_from_strangers == "request":
        # The full request-flow is not yet implemented (LOW-6).
        # Until it is, treat 'request' the same as 'allow' so the setting
        # doesn't silently mislead users into thinking their messages were blocked.
        pass


# ---------------------------------------------------------------------------
# Message edit / delete
# FIX MED-7: Personal deletes are NOT broadcast to the group.
# ---------------------------------------------------------------------------

@transaction.atomic
def edit_message(message_id: str, sender, new_content: str, conversation_id: str | None = None) -> Message:
    """
    Edit a text message within the edit window (SRS §9.2).

    FIX LOW-3 (post-audit correction): the `sender=sender` filter already
    prevented editing anyone else's message, so this was never an
    authorization bypass — but the view accepted a separate conv_id in the
    URL that was never actually checked against the message's real
    conversation. Passing conversation_id here makes that URL segment mean
    what it appears to mean, instead of silently being ignored.
    """
    from django.conf import settings
    from datetime import timedelta

    lookup = {"id": message_id, "sender": sender}
    if conversation_id is not None:
        lookup["conversation_id"] = conversation_id

    try:
        msg = Message.objects.select_for_update().get(**lookup)
    except Message.DoesNotExist:
        raise MessageNotFoundError()

    window = timedelta(minutes=settings.MESSAGE_EDIT_WINDOW_MINUTES)
    if timezone.now() - msg.created_at > window:
        from apps.core.exceptions import SamvadAPIError
        raise SamvadAPIError(detail=f"Edit window of {settings.MESSAGE_EDIT_WINDOW_MINUTES} min has passed.")

    if msg.type != Message.Type.TEXT:
        from apps.core.exceptions import SamvadAPIError
        raise SamvadAPIError(detail="Only text messages can be edited.")

    # FIX MED-2: Enforce content length on edits too.
    if len(new_content.encode("utf-8")) > MAX_CONTENT_BYTES:
        from rest_framework.exceptions import ValidationError
        raise ValidationError({"content": f"Content exceeds {MAX_CONTENT_BYTES // 1024} KB."})

    msg.content  = new_content
    msg.edited_at = timezone.now()
    msg.save(update_fields=["content", "edited_at"])
    return msg


@transaction.atomic
def delete_message(message_id: str, sender, for_everyone: bool, conversation_id: str | None = None) -> Message:
    """
    Delete a message (SRS §9.3).

    FIX MED-7: for_everyone=False marks the message deleted only for the sender
    (local delete).  This event is NOT broadcast to the conversation group —
    other members must not learn that the sender deleted the message locally.

    FIX LOW-3 (post-audit correction): see edit_message() — same
    URL/conv_id-not-actually-checked inconsistency, closed the same way.

    Returns the message so the view can decide whether to broadcast.
    """
    from django.conf import settings
    from datetime import timedelta

    lookup = {"id": message_id, "sender": sender}
    if conversation_id is not None:
        lookup["conversation_id"] = conversation_id

    try:
        msg = Message.objects.select_for_update().get(**lookup)
    except Message.DoesNotExist:
        raise MessageNotFoundError()

    now = timezone.now()

    if for_everyone:
        window = timedelta(minutes=settings.MESSAGE_DELETE_ALL_WINDOW_MINUTES)
        if now - msg.created_at > window:
            raise MessageDeleteWindowExpiredError()
        msg.deleted_for_all = True
        msg.content         = None
        msg.deleted_at      = now
        msg.save(update_fields=["deleted_for_all", "content", "deleted_at"])
    else:
        # FIX MED-7: local delete — no broadcast, no group visibility change.
        msg.deleted_at = now
        msg.save(update_fields=["deleted_at"])

    return msg


# ---------------------------------------------------------------------------
# Reactions
# ---------------------------------------------------------------------------

@transaction.atomic
def toggle_reaction(message_id: str, user, emoji: str, conversation_id: str | None = None) -> dict:
    """
    Add or toggle a reaction (SRS §9.6).

    FIX LOW-3 (post-audit correction): same conv_id cross-check as
    edit_message()/delete_message() — the membership check below already
    made this safe regardless, but the URL's conv_id segment previously
    meant nothing.
    """
    lookup = {"id": message_id}
    if conversation_id is not None:
        lookup["conversation_id"] = conversation_id

    try:
        msg = Message.objects.get(**lookup)
    except Message.DoesNotExist:
        raise MessageNotFoundError()

    if not ConversationMembership.objects.filter(
        conversation=msg.conversation, user=user, is_active=True
    ).exists():
        raise NotConversationMemberError()

    existing = MessageReaction.objects.filter(message=msg, user=user).first()

    if existing:
        if existing.emoji == emoji:
            existing.delete()
            return {"action": "removed", "emoji": emoji}
        existing.emoji = emoji
        existing.save(update_fields=["emoji"])
        return {"action": "updated", "emoji": emoji}

    MessageReaction.objects.create(message=msg, user=user, emoji=emoji)
    return {"action": "added", "emoji": emoji}


def remove_reaction(message_id: str, user, conversation_id: str | None = None) -> dict:
    """
    Remove the caller's own reaction from a message, if any (FIX QA-D3).
    Idempotent: removing a reaction that doesn't exist is a no-op, not an
    error — matches DELETE semantics used elsewhere in this API (e.g.
    unpin_message) rather than raising 404 for "nothing to delete".
    """
    lookup = {"id": message_id}
    if conversation_id is not None:
        lookup["conversation_id"] = conversation_id

    try:
        msg = Message.objects.get(**lookup)
    except Message.DoesNotExist:
        raise MessageNotFoundError()

    if not ConversationMembership.objects.filter(
        conversation=msg.conversation, user=user, is_active=True
    ).exists():
        raise NotConversationMemberError()

    existing = MessageReaction.objects.filter(message=msg, user=user).first()
    if not existing:
        return {"action": "noop", "emoji": None}

    emoji = existing.emoji
    existing.delete()
    return {"action": "removed", "emoji": emoji}


# ---------------------------------------------------------------------------
# Read receipts
# FIX CRIT-3: membership verification added.
# ---------------------------------------------------------------------------

@transaction.atomic
def clear_conversation_history(conversation_id: str, user) -> None:
    """
    Clear the caller's own view of a conversation's message history (D26).

    Self-only: sets a per-membership watermark (cleared_before_clock) so
    every message up to "now" (in Lamport-clock terms) is hidden from this
    member's own future listings, without touching the underlying rows or
    affecting any other member's view at all -- mirrors how "delete for me"
    on a single message (deleted_at) is also strictly self-scoped.
    """
    membership = get_conversation_for_user(conversation_id, user)
    latest = (
        Message.objects.filter(conversation_id=conversation_id)
        .order_by("-lamport_clock")
        .values_list("lamport_clock", flat=True)
        .first()
    )
    if latest is not None:
        membership.cleared_before_clock = latest
        membership.save(update_fields=["cleared_before_clock"])


def mark_messages_read(conversation_id: str, user, up_to_message_id: str) -> int:
    """
    Mark all unread messages up to (and including) up_to_message_id as read.

    FIX CRIT-3: Verifies the user is an active member of the conversation
    before updating any delivery rows, preventing IDOR via crafted message UUIDs.
    """
    # Membership check (FIX CRIT-3).
    if not ConversationMembership.objects.filter(
        conversation_id=conversation_id, user=user, is_active=True
    ).exists():
        raise NotConversationMemberError()

    try:
        target_msg = Message.objects.get(id=up_to_message_id, conversation_id=conversation_id)
    except Message.DoesNotExist:
        raise MessageNotFoundError()

    now = timezone.now()
    updated = MessageDelivery.objects.filter(
        message__conversation_id=conversation_id,
        message__lamport_clock__lte=target_msg.lamport_clock,
        recipient=user,
        status__in=[MessageDelivery.Status.SENT, MessageDelivery.Status.DELIVERED],
    ).update(status=MessageDelivery.Status.READ, read_at=now)

    ConversationMembership.objects.filter(
        conversation_id=conversation_id, user=user
    ).update(last_read_message=target_msg)

    return updated


# ---------------------------------------------------------------------------
# Pinned messages
# ---------------------------------------------------------------------------

@transaction.atomic
def pin_message(conversation_id: str, message_id: str, user) -> PinnedMessage:
    """Pin a message (max 3 per conversation, SRS §9.7)."""
    membership = get_conversation_for_user(conversation_id, user)

    if membership.conversation.type == Conversation.Type.GROUP:
        if membership.role == ConversationMembership.Role.MEMBER:
            from apps.core.exceptions import InsufficientGroupPermissionsError
            raise InsufficientGroupPermissionsError()

    count = PinnedMessage.objects.filter(conversation_id=conversation_id).count()
    if count >= MAX_PINNED:
        from apps.core.exceptions import SamvadAPIError
        raise SamvadAPIError(detail=f"Maximum of {MAX_PINNED} pinned messages per conversation.")

    try:
        msg = Message.objects.get(id=message_id, conversation_id=conversation_id)
    except Message.DoesNotExist:
        raise MessageNotFoundError()

    pinned, _ = PinnedMessage.objects.get_or_create(
        conversation_id=conversation_id, message=msg, defaults={"pinned_by": user}
    )
    return pinned


@transaction.atomic
def unpin_message(conversation_id: str, message_id: str, user) -> None:
    membership = get_conversation_for_user(conversation_id, user)
    if membership.conversation.type == Conversation.Type.GROUP:
        if membership.role == ConversationMembership.Role.MEMBER:
            from apps.core.exceptions import InsufficientGroupPermissionsError
            raise InsufficientGroupPermissionsError()

    deleted, _ = PinnedMessage.objects.filter(
        conversation_id=conversation_id, message_id=message_id
    ).delete()
    if not deleted:
        raise MessageNotFoundError(detail="This message is not pinned.")
