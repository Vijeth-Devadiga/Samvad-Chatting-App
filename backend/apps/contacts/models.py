"""
Contacts models (SRS §4.2.6 – 4.2.7).

contacts_contact — Directed contact relationship (A added B; B may not know).
contacts_block   — Directed block relationship.
"""
from __future__ import annotations

import uuid

from django.db import models


class Contact(models.Model):
    """
    A unidirectional "I know this person" relationship (SRS §4.2.6).

    owner    → the user who added the contact
    contact_user → the user being added
    nickname → local alias visible only to the owner
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="contacts",
    )
    contact_user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="contact_of",
    )
    nickname = models.CharField(max_length=100, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "contacts_contact"
        unique_together = [("owner", "contact_user")]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(owner=models.F("contact_user")),
                name="no_self_contact",
            )
        ]
        indexes = [
            models.Index(fields=["owner"], name="idx_contact_owner"),
        ]

    def __str__(self) -> str:
        return f"Contact({self.owner_id} → {self.contact_user_id})"


class Block(models.Model):
    """
    A directed block relationship (SRS §4.2.7).

    blocker → the user who initiated the block
    blocked → the user who has been blocked
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    blocker = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="blocked_users",
    )
    blocked = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="blocked_by_users",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "contacts_block"
        unique_together = [("blocker", "blocked")]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(blocker=models.F("blocked")),
                name="no_self_block",
            )
        ]
        indexes = [
            models.Index(fields=["blocker"], name="idx_block_blocker"),
            models.Index(fields=["blocked"], name="idx_block_blocked"),
        ]

    def __str__(self) -> str:
        return f"Block({self.blocker_id} → {self.blocked_id})"


class ReportedContent(models.Model):
    """Abuse report for a message, profile, or group (SRS §4.2.19)."""

    class ContentType(models.TextChoices):
        MESSAGE = "message", "Message"
        PROFILE = "profile", "Profile"
        GROUP = "group", "Group"

    class Reason(models.TextChoices):
        SPAM = "spam", "Spam"
        HARASSMENT = "harassment", "Harassment"
        HATE_SPEECH = "hate_speech", "Hate Speech"
        NSFW = "nsfw", "NSFW Content"
        MISINFORMATION = "misinformation", "Misinformation"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        REVIEWING = "reviewing", "Under review"
        RESOLVED = "resolved", "Resolved"
        DISMISSED = "dismissed", "Dismissed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reporter = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="submitted_reports",
    )
    reported_user = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reports_against",
    )
    content_type = models.CharField(max_length=20, choices=ContentType.choices)
    content_id = models.UUIDField()
    reason = models.CharField(max_length=50, choices=Reason.choices)
    description = models.TextField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    resolved_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_reports",
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "reports_reportedcontent"
        indexes = [
            models.Index(fields=["status", "-created_at"], name="idx_report_status"),
        ]
