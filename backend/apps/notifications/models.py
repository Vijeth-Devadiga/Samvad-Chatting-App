"""
Notifications model (SRS §4.2.16).

notifications_notification — In-app notification records.
"""
from __future__ import annotations

import uuid

from django.db import models


class Notification(models.Model):
    """In-app notification (SRS §4.2.16)."""

    class Type(models.TextChoices):
        NEW_MESSAGE = "new_message", "New message"
        GROUP_INVITE = "group_invite", "Group invite"
        MENTION = "mention", "Mention"
        REACTION = "reaction", "Reaction"
        SYSTEM = "system", "System notification"
        JOIN_REQUEST = "join_request", "Group join request"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    type = models.CharField(max_length=50, choices=Type.choices)
    reference_id = models.UUIDField(null=True, blank=True)    # message_id or group_id
    reference_type = models.CharField(max_length=50, null=True, blank=True)
    title = models.CharField(max_length=200, null=True, blank=True)
    body = models.TextField(null=True, blank=True)
    data = models.JSONField(null=True, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "notifications_notification"
        indexes = [
            models.Index(
                fields=["recipient", "-created_at"],
                name="idx_notif_recipient_unread",
                condition=models.Q(is_read=False),
            ),
        ]

    def __str__(self) -> str:
        return f"Notification({self.type!r} for {self.recipient_id})"


class PushSubscription(models.Model):
    """Web Push / FCM subscription record."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device = models.OneToOneField(
        "accounts.Device",
        on_delete=models.CASCADE,
        related_name="push_subscription",
    )
    subscription_data = models.JSONField()    # Full W3C PushSubscription JSON
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "notifications_pushsubscription"
