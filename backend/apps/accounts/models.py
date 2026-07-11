"""
Accounts models (SRS §4.2.1 – 4.2.3).

accounts_user           — Core identity; phone-number authenticated.
accounts_userprofile    — Display fields shown to other users.
accounts_device         — Per-device session tracking (max 5 per user).

FIX MED-8: Device now uses a server-generated `stable_token` (UUID) as its
           stable identity key rather than the client-provided `device_name`.
           The client generates a UUID on first install, stores it locally, and
           presents it on every subsequent login. `device_name` becomes a display
           label only, preventing an attacker who hijacks an OTP from silently
           taking over a victim's registered device session by name-colliding.
"""
from __future__ import annotations

import uuid

from django.contrib.auth.models import AbstractBaseUser, BaseUserManager
from django.core.validators import RegexValidator
from django.db import models

PHONE_E164_VALIDATOR = RegexValidator(
    regex=r"^\+[1-9]\d{6,14}$",
    message="Phone number must be in E.164 format, e.g. +14155551234.",
)


class UserManager(BaseUserManager):
    """Minimal manager — authentication is OTP-based, not password-based."""

    def create_user(self, phone_number: str, full_name: str, **extra) -> "User":
        if not phone_number:
            raise ValueError("Phone number is required.")
        user = self.model(phone_number=phone_number, full_name=full_name, **extra)
        user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(self, *args, **kwargs):
        raise NotImplementedError("Samvad uses OTP auth; create admin users via the admin panel.")


class User(AbstractBaseUser):
    """Core user identity (SRS §4.2.1)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone_number = models.CharField(
        max_length=20, unique=True, validators=[PHONE_E164_VALIDATOR]
    )
    phone_verified = models.BooleanField(default=False)
    full_name = models.CharField(max_length=100)
    username = models.CharField(max_length=50, unique=True, null=True, blank=True)
    date_joined = models.DateTimeField(auto_now_add=True)
    last_active = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_platform_banned = models.BooleanField(default=False)
    storage_used_bytes = models.BigIntegerField(default=0)
    storage_quota_bytes = models.BigIntegerField(default=2 * 1024**3)

    deletion_requested_at = models.DateTimeField(null=True, blank=True)
    deletion_grace_until = models.DateTimeField(null=True, blank=True)

    USERNAME_FIELD = "phone_number"
    REQUIRED_FIELDS = ["full_name"]

    objects = UserManager()

    class Meta:
        db_table = "accounts_user"
        indexes = [
            models.Index(fields=["phone_number"], name="idx_user_phone"),
            models.Index(fields=["last_active"], name="idx_user_last_active"),
            models.Index(fields=["username"], name="idx_user_username"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(phone_number__regex=r"^\+[1-9]\d{6,14}$"),
                name="phone_e164",
            )
        ]

    def __str__(self) -> str:
        from apps.core.utils import mask_phone
        return f"User({mask_phone(self.phone_number)})"

    @property
    def remaining_storage_bytes(self) -> int:
        return max(0, self.storage_quota_bytes - self.storage_used_bytes)

    @property
    def is_deletion_pending(self) -> bool:
        return self.deletion_requested_at is not None


class UserProfile(models.Model):
    """User profile — display fields visible to other users (SRS §4.2.2)."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile", primary_key=True)
    about = models.CharField(max_length=500, default="Hey there! I am using Samvad.")
    avatar_url = models.TextField(null=True, blank=True)
    avatar_thumb_url = models.TextField(null=True, blank=True)
    avatar_key = models.TextField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "accounts_userprofile"

    def __str__(self) -> str:
        return f"Profile({self.user_id})"


class Device(models.Model):
    """
    Device session record (SRS §4.2.3).

    FIX MED-8: `stable_token` (client-generated UUID4, stored on device) is the
    stable identity key. `device_name` is now a human-readable display label only.
    The `unique_together` constraint uses (user, stable_token) instead of
    (user, device_name), preventing name-collision session hijacking.
    """

    class DeviceType(models.TextChoices):
        WEB = "web", "Web"
        ANDROID = "android", "Android"
        IOS = "ios", "iOS"

    class PushPlatform(models.TextChoices):
        FCM = "fcm", "Firebase Cloud Messaging"
        APNS = "apns", "Apple Push Notification Service"
        WEB_PUSH = "web_push", "Web Push"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="devices")

    # FIX MED-8: Stable identity token — client generates once on first install.
    # Server-side UUID is the canonical key; device_name is display-only.
    stable_token = models.UUIDField(db_index=True)

    device_name = models.CharField(max_length=200)
    device_type = models.CharField(max_length=20, choices=DeviceType.choices)
    push_token = models.TextField(null=True, blank=True)
    push_platform = models.CharField(
        max_length=20, choices=PushPlatform.choices, null=True, blank=True
    )
    last_seen = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    ip_country = models.CharField(max_length=2, null=True, blank=True)

    class Meta:
        db_table = "accounts_device"
        # FIX MED-8: Key on (user, stable_token) not (user, device_name).
        unique_together = [("user", "stable_token")]
        indexes = [
            models.Index(fields=["user", "is_active"], name="idx_device_user"),
        ]

    def __str__(self) -> str:
        return f"Device({self.device_name!r} for {self.user_id})"
