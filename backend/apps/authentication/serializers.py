"""Authentication serializers — request and response validation.

FIX MED-8: DeviceInfoSerializer now requires stable_token (UUID4) instead of
using device_name as the identity key.
"""
from __future__ import annotations
from rest_framework import serializers
from apps.core.utils import validate_e164


class RegisterRequestSerializer(serializers.Serializer):
    phone_number = serializers.CharField(max_length=20)
    full_name    = serializers.CharField(min_length=2, max_length=100)

    def validate_phone_number(self, value: str) -> str:
        if not validate_e164(value):
            from apps.core.exceptions import InvalidPhoneNumberError
            raise InvalidPhoneNumberError()
        return value

    def validate_full_name(self, value: str) -> str:
        return value.strip()


class LoginRequestSerializer(serializers.Serializer):
    phone_number = serializers.CharField(max_length=20)

    def validate_phone_number(self, value: str) -> str:
        if not validate_e164(value):
            from apps.core.exceptions import InvalidPhoneNumberError
            raise InvalidPhoneNumberError()
        return value


class DeviceInfoSerializer(serializers.Serializer):
    """
    FIX MED-8: stable_token is a UUID4 generated once on device first-launch
    and persisted locally.  It is the canonical identity key — device_name
    is a display label only.
    """
    DEVICE_TYPES   = ["web", "android", "ios"]
    PUSH_PLATFORMS = ["fcm", "apns", "web_push"]

    stable_token  = serializers.UUIDField(
        help_text="UUID4 generated on first install and persisted on-device."
    )
    device_name   = serializers.CharField(max_length=200)
    device_type   = serializers.ChoiceField(choices=DEVICE_TYPES)
    push_token    = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    push_platform = serializers.ChoiceField(
        choices=PUSH_PLATFORMS, required=False, allow_null=True
    )


class VerifyOTPRequestSerializer(serializers.Serializer):
    request_id  = serializers.UUIDField()
    otp         = serializers.RegexField(regex=r"^\d{6}$", max_length=6)
    device_info = DeviceInfoSerializer()
    full_name   = serializers.CharField(min_length=2, max_length=100, required=False)


def serialize_user_profile(
    user, viewer=None, visibility: dict | None = None, is_self: bool = False
) -> dict:
    """Build the UserProfile dict respecting privacy settings."""
    from apps.contacts.models import Block, Contact
    from django.core.cache import cache

    vis = visibility or {}
    presence    = cache.get(f"user:{user.id}:presence") or {}
    is_online   = presence.get("online", False)
    profile     = getattr(user, "profile", None)

    data: dict = {
        "id":              str(user.id),
        "full_name":       user.full_name,
        "username":        user.username,
        "about":           getattr(profile, "about", None) if vis.get("about", True) else None,
        "avatar_url":      getattr(profile, "avatar_url", None) if vis.get("profile_photo", True) else None,
        "avatar_thumb_url":getattr(profile, "avatar_thumb_url", None) if vis.get("profile_photo", True) else None,
        "phone_verified":  user.phone_verified,
        "date_joined":     user.date_joined.isoformat(),
        "last_seen":       user.last_active.isoformat() if (user.last_active and vis.get("last_seen")) else None,
        "is_online":       is_online if vis.get("online_status") else None,
        "is_blocked_by_me":False,
        "has_blocked_me":  False,
    }

    if is_self:
        data["phone_number"] = user.phone_number
        data["is_contact"]   = None
    elif viewer is not None:
        data["is_contact"]    = Contact.objects.filter(owner=viewer, contact_user=user).exists()
        data["is_blocked_by_me"] = Block.objects.filter(blocker=viewer, blocked=user).exists()
        # FIX MED-9 (post-audit correction): this was previously hardcoded to
        # False above and never overwritten, so the API could never report
        # that the *viewed* user has blocked the viewer — confirmed live
        # during audit (GET /users/{id} on a user who had blocked the viewer
        # still returned has_blocked_me: false). Compute it for real.
        data["has_blocked_me"] = Block.objects.filter(blocker=user, blocked=viewer).exists()
    else:
        data["is_contact"] = False

    return data
