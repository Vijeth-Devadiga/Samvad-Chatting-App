"""
Conversation models (SRS §4.2.8 – 4.2.9).

conversations_conversation           — The conversation container.
conversations_conversationmembership — Per-user membership with local settings.

FIX MED-3: Lamport clock is now a column on Conversation itself, incremented
           via a single atomic UPDATE ... RETURNING inside a transaction lock.
           This eliminates the two-query race window that existed when the clock
           was derived from MAX(messages.lamport_clock).
"""
from __future__ import annotations

import uuid

from django.db import models


class Conversation(models.Model):
    """
    A conversation container (SRS §4.2.8).

    type=private → exactly 2 members
    type=group   → 2–1024 members; joined with groups_group (one-to-one extension)
    """

    class Type(models.TextChoices):
        PRIVATE = "private", "Private"
        GROUP = "group", "Group"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    type = models.CharField(max_length=10, choices=Type.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_message = models.ForeignKey(
        "messaging.Message",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    is_deleted = models.BooleanField(default=False)

    # FIX MED-3: Atomic Lamport clock — incremented by a single locked UPDATE,
    # not derived from MAX(messages.lamport_clock) across two queries.
    lamport_clock = models.BigIntegerField(default=0)

    class Meta:
        db_table = "conversations_conversation"
        indexes = [
            models.Index(fields=["-updated_at"], name="idx_conv_updated"),
            models.Index(fields=["type"], name="idx_conv_type"),
        ]

    def __str__(self) -> str:
        return f"Conversation({self.id}, type={self.type})"


class ConversationMembership(models.Model):
    """
    Per-user, per-conversation membership and local preferences (SRS §4.2.9).
    """

    class Role(models.TextChoices):
        MEMBER = "member", "Member"
        ADMIN = "admin", "Admin"
        OWNER = "owner", "Owner"

    class NotificationLevel(models.TextChoices):
        ALL = "all", "All messages"
        MENTIONS = "mentions", "Mentions only"
        NONE = "none", "No notifications"

    # FIX LOW-5: Valid disappearing TTL values (seconds).
    # None = off. Only these values are accepted.
    VALID_DISAPPEARING_TTLS = {30, 300, 3600, 86400, 604800}

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="memberships"
    )
    user = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE, related_name="conversation_memberships"
    )
    joined_at = models.DateTimeField(auto_now_add=True)
    left_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MEMBER)

    muted_until = models.DateTimeField(null=True, blank=True)
    muted_all = models.BooleanField(default=False)

    archived_at = models.DateTimeField(null=True, blank=True)
    pinned_at = models.DateTimeField(null=True, blank=True)

    # FIX QA-D26 (post-QA-pass correction): backs the "clear chat history for
    # me" feature the frontend has always had a button for
    # (ChatView.tsx clearHistoryMutation) but the backend never implemented.
    # A per-membership watermark (rather than per-message deletion rows) is
    # the standard, O(1)-to-write approach for "hide everything up to now
    # from my view" -- messages with lamport_clock <= this value are hidden
    # from this member's own message listing, without affecting any other
    # member's view or the underlying rows at all.
    cleared_before_clock = models.BigIntegerField(null=True, blank=True)
    notification_level = models.CharField(
        max_length=20,
        choices=NotificationLevel.choices,
        default=NotificationLevel.ALL,
    )

    last_read_message = models.ForeignKey(
        "messaging.Message",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    last_cleared_at = models.DateTimeField(null=True, blank=True)

    # FIX LOW-5: Only stored after being validated against VALID_DISAPPEARING_TTLS.
    disappearing_ttl_seconds = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = "conversations_conversationmembership"
        unique_together = [("conversation", "user")]
        indexes = [
            models.Index(fields=["user", "is_active"], name="idx_membership_user"),
            models.Index(fields=["conversation"], name="idx_membership_conv"),
        ]

    def __str__(self) -> str:
        return f"Membership({self.user_id} in {self.conversation_id})"

    @property
    def is_muted(self) -> bool:
        from django.utils import timezone
        if self.muted_all:
            return True
        if self.muted_until and timezone.now() < self.muted_until:
            return True
        return False

    @property
    def is_archived(self) -> bool:
        return self.archived_at is not None

    @property
    def is_pinned(self) -> bool:
        return self.pinned_at is not None
