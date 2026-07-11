"""
Group model (SRS §4.2.10).

groups_group — Extends Conversation(type=group) with group-specific metadata.
"""
from __future__ import annotations

import secrets
import uuid

from django.db import models


class Group(models.Model):
    """
    Group chat extension of Conversation (SRS §4.2.10).

    One-to-one with Conversation via the `conversation` field (which IS the
    primary key).  All messaging goes through the parent Conversation;
    group-specific fields live here.
    """

    # Deliberate: PK is the conversation_id (same UUID).
    conversation = models.OneToOneField(
        "conversations.Conversation",
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="group",
    )
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=500, null=True, blank=True)
    avatar_url = models.TextField(null=True, blank=True)
    avatar_thumb_url = models.TextField(null=True, blank=True)
    avatar_key = models.TextField(null=True, blank=True)

    # Invite link management (SRS §11.4)
    invite_link_token = models.CharField(max_length=64, unique=True, null=True, blank=True)
    invite_link_active = models.BooleanField(default=True)

    member_limit = models.IntegerField(default=1024)
    created_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.RESTRICT,  # Prevent deleting owner; handle transfer first.
        related_name="created_groups",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Group settings stored as JSONB (SRS §4.2.10).
    only_admins_can_send = models.BooleanField(default=False)
    only_admins_can_edit_info = models.BooleanField(default=False)
    disappearing_messages_ttl = models.IntegerField(null=True, blank=True)
    approval_required_to_join = models.BooleanField(default=False)

    class Meta:
        db_table = "groups_group"
        indexes = [
            # Partial index: active invite links only. Created via RunSQL in migration.
            models.Index(fields=["invite_link_token"], name="idx_group_invite"),
        ]

    def __str__(self) -> str:
        return f"Group({self.name!r})"

    def generate_invite_token(self) -> str:
        """Generate a new secure invite link token and save it."""
        token = secrets.token_urlsafe(48)
        self.invite_link_token = token
        self.invite_link_active = True
        self.save(update_fields=["invite_link_token", "invite_link_active"])
        return token


class GroupJoinRequest(models.Model):
    """Pending approval request to join a group (SRS §11.4 approval flow)."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name="join_requests")
    user = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE, related_name="group_join_requests"
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    reviewed_by = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_join_requests",
    )
    requested_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "groups_joinrequest"
        unique_together = [("group", "user")]
