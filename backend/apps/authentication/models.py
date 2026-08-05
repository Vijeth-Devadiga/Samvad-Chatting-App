"""
Authentication models (SRS §4.2.4 – 4.2.5).

authentication_otprequest  — Stores HMAC hash of OTP; tracks attempts.
authentication_refreshtoken — Tracks refresh token family for rotation & replay detection.
"""
from __future__ import annotations

import uuid

from django.db import models


class OTPRequest(models.Model):
    """
    An OTP send event (SRS §4.2.4).

    The raw OTP is NEVER stored — only an HMAC-SHA256 hash.
    Attempt counting and expiry are enforced at the application level
    and backed by DB constraints.
    """

    class Purpose(models.TextChoices):
        LOGIN = "login", "Login"
        REGISTER = "register", "Register"
        PHONE_CHANGE = "phone_change", "Phone Change"
        ACCOUNT_DELETION = "account_deletion", "Account Deletion"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone_number = models.CharField(max_length=20)
    otp_hash = models.CharField(max_length=256)     # HMAC-SHA256(OTP + phone + timestamp)
    otp_timestamp = models.CharField(max_length=50) # ISO timestamp used in the HMAC message
    purpose = models.CharField(max_length=30, choices=Purpose.choices, default=Purpose.LOGIN)
    expires_at = models.DateTimeField()
    verified_at = models.DateTimeField(null=True, blank=True)
    ip_address = models.GenericIPAddressField()
    attempt_count = models.SmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "authentication_otprequest"
        indexes = [
            models.Index(
                fields=["phone_number", "-created_at"], name="idx_otp_phone_created"
            ),
            # Partial index on active (unverified) OTPs for fast lookup.
            # Django doesn't natively support partial index conditions on
            # CharField IS NULL, so we handle this at DB level via migration
            # SQL — see the accompanying migration.
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(attempt_count__lte=5),
                name="max_attempts",
            )
        ]

    def __str__(self) -> str:
        return f"OTPRequest({self.id}, purpose={self.purpose})"

    @property
    def is_expired(self) -> bool:
        from django.utils import timezone
        return timezone.now() > self.expires_at

    @property
    def is_verified(self) -> bool:
        return self.verified_at is not None

    @property
    def attempts_remaining(self) -> int:
        from django.conf import settings
        return max(0, settings.OTP_MAX_ATTEMPTS - self.attempt_count)


class RefreshToken(models.Model):
    """
    Refresh token registry (SRS §4.2.5).

    Tracks refresh token family for single-use rotation and theft detection.
    The raw token is NEVER stored — only its SHA-256 hash.
    """

    # jti is the JWT "JWT ID" claim — used as the primary key and in Redis blacklist.
    jti = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE, related_name="refresh_tokens"
    )
    device = models.ForeignKey(
        "accounts.Device",
        on_delete=models.CASCADE,
        related_name="refresh_tokens",
        null=True,
        blank=True,
    )
    token_hash = models.CharField(max_length=256)  # SHA-256 of raw JWT
    issued_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    replaced_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replaced_from",
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    # FIX MED-10 (post-audit correction): rotate_refresh_token() previously
    # blacklisted the *refresh* token's own jti when rotating, under the
    # mistaken assumption that was the paired access token's jti — the two
    # are independently random UUIDs, so the real access token issued
    # alongside this refresh token was never actually revoked on rotation.
    # Storing it here lets rotation blacklist the correct jti.
    paired_access_jti = models.UUIDField(null=True, blank=True)

    class Meta:
        db_table = "authentication_refreshtoken"
        indexes = [
            models.Index(fields=["user"], name="idx_refresh_user"),
            models.Index(fields=["expires_at"], name="idx_refresh_expires"),
        ]

    def __str__(self) -> str:
        return f"RefreshToken(jti={self.jti}, user={self.user_id})"

    @property
    def is_revoked(self) -> bool:
        return self.revoked_at is not None

    @property
    def is_expired(self) -> bool:
        from django.utils import timezone
        return timezone.now() > self.expires_at
