"""
Privacy settings model (SRS §4.2.17).

privacy_privacysettings — Per-user visibility and interaction preferences.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from django.db import models

if TYPE_CHECKING:
    from apps.accounts.models import User


class Visibility(models.TextChoices):
    EVERYONE = "everyone", "Everyone"
    CONTACTS = "contacts", "Contacts only"
    NOBODY = "nobody", "Nobody"


class MessageFromStrangers(models.TextChoices):
    ALLOW = "allow", "Allow"
    BLOCK = "block", "Block"
    REQUEST = "request", "Require approval"


class PrivacySettings(models.Model):
    """
    Privacy configuration for a user (SRS §4.2.17).

    Created automatically alongside the User record on registration.
    All fields default to conservative but usable values.
    """

    user = models.OneToOneField(
        "accounts.User",
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="privacy_settings",
    )
    last_seen_visibility = models.CharField(
        max_length=20, choices=Visibility.choices, default=Visibility.CONTACTS
    )
    profile_photo_visibility = models.CharField(
        max_length=20, choices=Visibility.choices, default=Visibility.CONTACTS
    )
    about_visibility = models.CharField(
        max_length=20, choices=Visibility.choices, default=Visibility.CONTACTS
    )
    read_receipts_enabled = models.BooleanField(default=True)
    typing_indicators_enabled = models.BooleanField(default=True)
    online_status_visible = models.BooleanField(default=True)
    groups_add_permission = models.CharField(
        max_length=20, choices=Visibility.choices, default=Visibility.CONTACTS
    )
    message_from_strangers = models.CharField(
        max_length=20,
        choices=MessageFromStrangers.choices,
        default=MessageFromStrangers.ALLOW,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "privacy_privacysettings"

    def __str__(self) -> str:
        return f"PrivacySettings({self.user_id})"


# ---------------------------------------------------------------------------
# Privacy filter helper (SRS Build Plan B3 — REQ-PRIV-001–006)
#
# This is THE single source of truth for privacy enforcement.
# Every endpoint that returns a UserProfile MUST call this function.
# Never duplicate the logic elsewhere.
# ---------------------------------------------------------------------------

def apply_privacy_filter(viewer: "User", target: "User") -> dict:
    """
    Return a dict of which profile fields the *viewer* is allowed to see
    for *target*, based on target's privacy settings and their relationship.

    Relationship categories:
      - self    → viewer IS target
      - contact → viewer has target in their contact list
      - stranger→ no relationship

    Returns a dict with boolean flags: {field: visible}.
    """
    from apps.contacts.models import Contact, Block

    if str(viewer.id) == str(target.id):
        # Self can always see everything.
        return {
            "last_seen": True,
            "profile_photo": True,
            "about": True,
            "online_status": True,
            "read_receipts": True,
        }

    # Check if the viewer has blocked the target or vice-versa.
    is_blocked = Block.objects.filter(
        models.Q(blocker=viewer, blocked=target) | models.Q(blocker=target, blocked=viewer)
    ).exists()

    if is_blocked:
        return {
            "last_seen": False,
            "profile_photo": False,
            "about": False,
            "online_status": False,
            "read_receipts": False,
        }

    # Determine relationship.
    is_contact = Contact.objects.filter(owner=viewer, contact_user=target).exists()
    relationship = "contact" if is_contact else "stranger"

    try:
        ps = target.privacy_settings
    except PrivacySettings.DoesNotExist:
        # Fallback — deny sensitive fields if settings are somehow missing.
        return {
            "last_seen": False,
            "profile_photo": False,
            "about": False,
            "online_status": False,
            "read_receipts": False,
        }

    def _allowed(visibility: str) -> bool:
        if visibility == Visibility.EVERYONE:
            return True
        if visibility == Visibility.CONTACTS:
            return relationship == "contact"
        return False  # NOBODY

    return {
        "last_seen": _allowed(ps.last_seen_visibility),
        "profile_photo": _allowed(ps.profile_photo_visibility),
        "about": _allowed(ps.about_visibility),
        "online_status": ps.online_status_visible and _allowed(ps.last_seen_visibility),
        "read_receipts": ps.read_receipts_enabled,
    }
