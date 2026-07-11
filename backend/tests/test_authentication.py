"""
Unit tests for authentication flows.
Covers all CRIT/HIGH/MED fixes that touch auth services.
"""
import uuid
import pytest
from unittest.mock import patch
from django.test import TestCase
from django.conf import settings
from apps.accounts.models import User, UserProfile, Device
from apps.authentication.models import OTPRequest, RefreshToken
from apps.privacy.models import PrivacySettings
from apps.core.utils import generate_otp, hash_otp, verify_otp_hash, utcnow, atomic_rate_limit


def _ensure_keys():
    from pathlib import Path
    if not Path(settings.JWT_PRIVATE_KEY_PATH).exists():
        from django.core.management import call_command
        call_command("generate_keys")


def _make_otp_request(phone="+14155550001", purpose=OTPRequest.Purpose.LOGIN, minutes=10):
    from datetime import timedelta
    from django.utils import timezone
    otp_code  = "654321"
    ts        = utcnow().isoformat()
    req = OTPRequest.objects.create(
        phone_number = phone,
        otp_hash     = hash_otp(otp_code, phone, ts),
        otp_timestamp= ts,
        purpose      = purpose,
        expires_at   = timezone.now() + timedelta(minutes=minutes),
        ip_address   = "127.0.0.1",
    )
    return req, otp_code


def _make_user(phone, name):
    u = User.objects.create_user(phone_number=phone, full_name=name, phone_verified=True)
    UserProfile.objects.create(user=u)
    PrivacySettings.objects.create(user=u)
    return u


# ---------------------------------------------------------------------------
# Core utility tests
# ---------------------------------------------------------------------------

class TestOTPUtils(TestCase):
    def test_otp_length(self):
        assert len(generate_otp()) == settings.OTP_LENGTH

    def test_otp_is_digits(self):
        assert generate_otp().isdigit()

    def test_otp_hash_roundtrip(self):
        otp, phone, ts = "123456", "+14155551234", utcnow().isoformat()
        h = hash_otp(otp, phone, ts)
        assert verify_otp_hash(otp, phone, ts, h)

    def test_wrong_otp_fails(self):
        otp, phone, ts = "123456", "+14155551234", utcnow().isoformat()
        h = hash_otp(otp, phone, ts)
        assert not verify_otp_hash("000000", phone, ts, h)

    def test_e164_validation(self):
        from apps.core.utils import validate_e164
        assert validate_e164("+14155551234")
        assert not validate_e164("14155551234")
        assert not validate_e164("+1")
        assert not validate_e164("")

    def test_otp_separator_changed_to_pipe(self):
        """FIX: HMAC message now uses pipe (|) not colon (:) as delimiter."""
        otp, phone, ts = "123456", "+14155551234", "2024-01-01T00:00:00+00:00"
        h = hash_otp(otp, phone, ts)
        # Verify the message format uses pipe — colons in ISO timestamps are safe
        import hmac, hashlib
        expected = hmac.new(
            settings.OTP_SECRET.encode(),
            f"{otp}|{phone}|{ts}".encode(),
            hashlib.sha256,
        ).hexdigest()
        assert h == expected


# ---------------------------------------------------------------------------
# Registration tests
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestRegistration(TestCase):
    def test_register_creates_otp_request(self):
        from apps.authentication.services import register_user
        with patch("apps.authentication.services._schedule_otp_dispatch"):
            req = register_user("+14155551234", "Alice Test", "127.0.0.1")
        assert req.phone_number == "+14155551234"
        assert req.purpose == OTPRequest.Purpose.REGISTER

    def test_register_duplicate_phone_raises(self):
        from apps.authentication.services import register_user
        from apps.core.exceptions import PhoneAlreadyRegisteredError
        _make_user("+14155551234", "Alice")
        with pytest.raises(PhoneAlreadyRegisteredError):
            register_user("+14155551234", "Alice Test", "127.0.0.1")

    def test_complete_registration_uses_explicit_full_name(self):
        """FIX LOW-1: full_name is an explicit parameter, not from otp_request.metadata."""
        _ensure_keys()
        from apps.authentication.services import verify_otp, complete_registration
        req, otp_code = _make_otp_request("+14155559999", OTPRequest.Purpose.REGISTER)
        otp_req = verify_otp(str(req.id), otp_code)
        device_info = {
            "stable_token": str(uuid.uuid4()),
            "device_name":  "Chrome",
            "device_type":  "web",
        }
        user, device, access_token, refresh_token = complete_registration(
            otp_req, "Alice Test", device_info, "127.0.0.1"
        )
        assert user.full_name == "Alice Test"
        assert UserProfile.objects.filter(user=user).exists()
        assert PrivacySettings.objects.filter(user=user).exists()


# ---------------------------------------------------------------------------
# OTP verification tests (CRIT-1 — transaction isolation)
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestOTPVerification(TestCase):
    def test_valid_otp_verifies(self):
        from apps.authentication.services import verify_otp
        req, otp_code = _make_otp_request()
        verified = verify_otp(str(req.id), otp_code)
        assert verified.verified_at is not None

    def test_wrong_otp_increments_attempts(self):
        from apps.authentication.services import verify_otp
        from apps.core.exceptions import InvalidOTPError
        req, _ = _make_otp_request()
        with pytest.raises(InvalidOTPError) as exc_info:
            verify_otp(str(req.id), "000000")
        assert exc_info.value.extra["remaining_attempts"] == settings.OTP_MAX_ATTEMPTS - 1

    def test_expired_otp_raises(self):
        from apps.authentication.services import verify_otp
        from apps.core.exceptions import OTPExpiredError
        req, otp_code = _make_otp_request(minutes=-1)
        with pytest.raises(OTPExpiredError):
            verify_otp(str(req.id), otp_code)

    def test_already_verified_otp_raises(self):
        from apps.authentication.services import verify_otp
        from apps.core.exceptions import InvalidOTPError
        req, otp_code = _make_otp_request()
        verify_otp(str(req.id), otp_code)
        with pytest.raises(InvalidOTPError):
            verify_otp(str(req.id), otp_code)


# ---------------------------------------------------------------------------
# JWT token tests
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestJWTAuthentication(TestCase):
    def setUp(self):
        _ensure_keys()
        self.user   = _make_user("+14155550002", "Bob")
        self.device = Device.objects.create(
            user=self.user, stable_token=uuid.uuid4(),
            device_name="Test Device", device_type="web",
        )

    def test_token_issue_and_decode(self):
        from apps.authentication.services import issue_token_pair
        from apps.core.authentication import decode_token
        access, _ = issue_token_pair(self.user, self.device)
        payload   = decode_token(access)
        assert payload["sub"] == str(self.user.id)
        assert payload["type"] == "access"

    def test_token_rotation(self):
        from apps.authentication.services import issue_token_pair, rotate_refresh_token
        _, refresh = issue_token_pair(self.user, self.device)
        new_access, new_refresh = rotate_refresh_token(refresh, "127.0.0.1")
        assert new_access and new_refresh
        assert new_refresh != refresh

    def test_replay_attack_revokes_family(self):
        """FIX HIGH-3: Reuse of replaced token revokes entire family."""
        from apps.authentication.services import issue_token_pair, rotate_refresh_token
        from apps.core.exceptions import TokenRevokedError
        _, refresh = issue_token_pair(self.user, self.device)
        rotate_refresh_token(refresh, "127.0.0.1")
        with pytest.raises(TokenRevokedError):
            rotate_refresh_token(refresh, "127.0.0.1")

    def test_family_revocation_sets_user_revoked_at(self):
        """FIX HIGH-3: Family revoke stamps per-user revocation time in Redis."""
        from apps.authentication.services import issue_token_pair, rotate_refresh_token
        from apps.core.authentication import get_user_revoked_at, set_user_revoked_at
        from apps.core.exceptions import TokenRevokedError
        _, refresh = issue_token_pair(self.user, self.device)
        rotate_refresh_token(refresh, "127.0.0.1")
        try:
            rotate_refresh_token(refresh, "127.0.0.1")
        except TokenRevokedError:
            pass
        ts = get_user_revoked_at(str(self.user.id))
        assert ts is not None

    def test_ws_ticket_issue_and_redeem(self):
        """FIX HIGH-1: WS ticket is single-use."""
        from apps.authentication.services import issue_ws_ticket, redeem_ws_ticket
        ticket = issue_ws_ticket(self.user, str(self.device.id))
        assert ticket
        result = redeem_ws_ticket(ticket)
        assert result is not None
        user_id, device_id = result
        assert user_id == str(self.user.id)
        # Second redemption must fail — single-use.
        assert redeem_ws_ticket(ticket) is None

    def test_stable_token_upsert(self):
        """FIX MED-8: Device upsert uses stable_token, not device_name."""
        from apps.authentication.services import get_or_create_device
        stable = uuid.uuid4()
        device_info = {
            "stable_token": str(stable),
            "device_name":  "Chrome",
            "device_type":  "web",
        }
        d1, _ = Device.objects.get_or_create(
            user=self.user, stable_token=stable,
            defaults={"device_name": "Chrome", "device_type": "web", "is_active": True},
        )
        # Same stable_token with a different name should update, not create.
        device_info["device_name"] = "Firefox"
        d2 = get_or_create_device(self.user, device_info, "127.0.0.1")
        assert d1.id == d2.id
        d2.refresh_from_db()
        assert d2.device_name == "Firefox"


# ---------------------------------------------------------------------------
# Rate limit atomic test
# ---------------------------------------------------------------------------

class TestAtomicRateLimit(TestCase):
    def test_allows_within_limit(self):
        from django.core.cache import cache
        cache.clear()
        result = atomic_rate_limit("rl:test:allow", 5, 60)
        assert result is True

    def test_blocks_over_limit(self):
        from django.core.cache import cache
        cache.clear()
        key = "rl:test:block"
        for _ in range(3):
            atomic_rate_limit(key, 3, 60)
        assert atomic_rate_limit(key, 3, 60) is False
