"""
Messaging models (SRS §4.2.11 – 4.2.14).

messages_message           — Core message record.
messages_messagedelivery   — Per-recipient delivery state machine.
messages_messagereaction   — Emoji reactions.
messages_pinnedmessage     — Pinned messages within a conversation.
"""
from __future__ import annotations

import uuid

from django.db import models


class Message(models.Model):
    """
    A message in a conversation (SRS §4.2.11).

    The `lamport_clock` field implements the per-conversation logical clock
    (SRS §2.2.2) which guarantees total ordering even under concurrent sends.

    `idempotency_key` is client-generated and deduplicated at
    (conversation_id, idempotency_key) to prevent duplicate submissions
    (SRS §2.2.2).
    """

    class Type(models.TextChoices):
        TEXT = "text", "Text"
        IMAGE = "image", "Image"
        VIDEO = "video", "Video"
        AUDIO = "audio", "Audio"
        VOICE = "voice", "Voice message"
        DOCUMENT = "document", "Document"
        LOCATION = "location", "Location"
        CONTACT_CARD = "contact_card", "Contact card"
        STICKER = "sticker", "Sticker"
        SYSTEM = "system", "System message"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        "conversations.Conversation",
        on_delete=models.CASCADE,
        related_name="messages",
    )
    sender = models.ForeignKey(
        "accounts.User",
        on_delete=models.RESTRICT,
        related_name="sent_messages",
    )
    type = models.CharField(max_length=20, choices=Type.choices)
    content = models.TextField(null=True, blank=True)   # Null for media-only or deleted
    idempotency_key = models.CharField(max_length=64)   # UUID4 from client

    # Threading (SRS §9.3)
    reply_to = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replies",
    )
    forwarded_from = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    is_forwarded = models.BooleanField(default=False)

    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(null=True, blank=True)
    edited_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)      # Soft-delete by sender
    deleted_for_all = models.BooleanField(default=False)          # "Delete for everyone"

    # Disappearing messages (SRS §9.8)
    expires_at = models.DateTimeField(null=True, blank=True)

    # Lamport logical clock (SRS §2.2.2) — set atomically on insert
    lamport_clock = models.BigIntegerField()

    # Client-side timestamp (display purposes; server time is authoritative)
    client_timestamp = models.DateTimeField()

    # Type-specific metadata (location, link_preview, waveform, etc.)
    metadata = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = "messages_message"
        unique_together = [("conversation", "idempotency_key")]
        indexes = [
            # Primary query pattern: messages in conversation ordered by clock.
            models.Index(
                fields=["conversation", "-lamport_clock"],
                name="idx_msg_conv_clock",
                condition=models.Q(deleted_for_all=False),
            ),
            models.Index(
                fields=["conversation", "-created_at"],
                name="idx_msg_conv_created",
            ),
            models.Index(fields=["sender"], name="idx_msg_sender"),
            models.Index(
                fields=["expires_at"],
                name="idx_msg_expires",
                condition=models.Q(expires_at__isnull=False),
            ),
            models.Index(
                fields=["reply_to"],
                name="idx_msg_reply",
                condition=models.Q(reply_to__isnull=False),
            ),
        ]

    def __str__(self) -> str:
        return f"Message({self.id}, type={self.type}, conv={self.conversation_id})"

    @property
    def is_edited(self) -> bool:
        return self.edited_at is not None

    @property
    def is_deleted(self) -> bool:
        return self.deleted_for_all or self.deleted_at is not None


class MessageDelivery(models.Model):
    """
    Per-recipient delivery state machine (SRS §4.2.12).

    States: pending → sent → delivered → read → failed

    A row exists for every (message, recipient) pair.  The sender is NOT
    included as a recipient.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent (server received)"
        DELIVERED = "delivered", "Delivered to device"
        READ = "read", "Read by recipient"
        FAILED = "failed", "Failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    message = models.ForeignKey(
        Message, on_delete=models.CASCADE, related_name="deliveries"
    )
    recipient = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="message_deliveries",
    )
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    failed_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        db_table = "messages_messagedelivery"
        unique_together = [("message", "recipient")]
        indexes = [
            models.Index(fields=["message"], name="idx_delivery_message"),
            models.Index(
                fields=["recipient", "status"],
                name="idx_delivery_recipient_unread",
                condition=models.Q(status__in=["pending", "sent", "delivered"]),
            ),
        ]

    def __str__(self) -> str:
        return f"Delivery({self.message_id} → {self.recipient_id}: {self.status})"


class MessageReaction(models.Model):
    """
    Emoji reaction on a message (SRS §4.2.13 / SRS §9.6).

    One emoji per (message, user) pair — adding a different emoji replaces
    the existing one; the same emoji toggles it off.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    message = models.ForeignKey(
        Message, on_delete=models.CASCADE, related_name="reactions"
    )
    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="message_reactions",
    )
    emoji = models.CharField(max_length=10)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "messages_messagereaction"
        unique_together = [("message", "user")]
        indexes = [
            models.Index(fields=["message"], name="idx_reaction_message"),
        ]

    def __str__(self) -> str:
        return f"Reaction({self.emoji!r} by {self.user_id} on {self.message_id})"


class PinnedMessage(models.Model):
    """
    Pinned message within a conversation (SRS §4.2.14 / SRS §9.7).

    Max 3 pinned messages per conversation (enforced at application level).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        "conversations.Conversation",
        on_delete=models.CASCADE,
        related_name="pinned_messages",
    )
    message = models.ForeignKey(
        Message,
        on_delete=models.CASCADE,
        related_name="pinned_in",
    )
    pinned_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        related_name="+",
    )
    pinned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "messages_pinnedmessage"
        unique_together = [("conversation", "message")]

    def __str__(self) -> str:
        return f"PinnedMessage({self.message_id} in {self.conversation_id})"
