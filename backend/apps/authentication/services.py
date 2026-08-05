"""
Authentication service layer (SRS §5.1 – §5.3).

Fixes applied:
  CRIT-1  — verify_otp is now wrapped in @transaction.atomic so
             select_for_update actually acquires a row-level PG lock.
  CRIT-2  — OTP rate limiting uses atomic_rate_limit() (Redis INCR+EXPIRE
             pipeline) instead of the former read-check-increment pattern.
  HIGH-3  — _revoke_token_family now calls set_user_revoked_at() so all
             outstanding access tokens for the user are instantly rejected.
  MED-6   — SMS dispatch is deferred to transaction.on_commit so a rollback
             cannot produce an OTP that references a non-existent DB row.
  MED-8   — get_or_create_device uses (user, stable_token) as the upsert key
             instead of the client-controlled device_name string.
  LOW-1   — Dead code referencing otp_request.metadata removed from
             complete_registration.
  LOW-2   — revoke_all_sessions uses bulk DB updates + a single WS broadcast
             instead of O(N) per-device loops.
"""
from __future__ import annotations

import logging
import uuid

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone as tz

from apps.accounts.models import Device, User, UserProfile
from apps.authentication.models import OTPRequest, RefreshToken
from apps.core.authentication import (
    blacklist_token,
    generate_access_token,
    generate_refresh_token,
    set_user_revoked_at,
)
from apps.core.exceptions import (
    AccountBannedError,
    AccountLockedError,
    MaxDevicesReachedError,
    OTPExpiredError,
    InvalidOTPError,
    OTPRateLimitError,
    PhoneAlreadyRegisteredError,
    TokenRevokedError,
    UserNotFoundError,
)
from apps.core.utils import (
    atomic_rate_limit,
    generate_otp,
    hash_otp,
    hash_token,
    utcnow,
    verify_otp_hash,
)
from apps.privacy.models import PrivacySettings

logger = logging.getLogger("samvad.auth")


# ---------------------------------------------------------------------------
# Rate limit helpers (SRS §5.3)
# FIX CRIT-2: Uses atomic_rate_limit() — single Redis pipeline per check.
# ---------------------------------------------------------------------------

def _check_otp_rate_limits(phone: str, ip: str) -> None:
    """
    Enforce OTP send rate limits atomically (SRS §5.3).
    Each bucket is checked with a Redis INCR+EXPIRE pipeline — no TOCTOU.
    """
    checks = [
        (f"otp:phone:1h:{phone}",  settings.OTP_RATE_LIMIT_PER_PHONE_PER_HOUR,  3600),
        (f"otp:phone:1d:{phone}",  settings.OTP_RATE_LIMIT_PER_PHONE_PER_DAY,   86400),
        (f"otp:ip:10m:{ip}",       settings.OTP_RATE_LIMIT_PER_IP_PER_10MIN,    600),
    ]
    for key, limit, window in checks:
        try:
            allowed = atomic_rate_limit(key, limit, window)
        except Exception:
            logger.error("OTP rate limit Redis unavailable for key %s; failing open", key)
            continue
        if not allowed:
            raise OTPRateLimitError()


def _check_phone_lockout(phone: str) -> None:
    """Raise AccountLockedError if the phone is in a failed-session lockout."""
    if cache.get(f"otp:lockout:{phone}"):
        raise AccountLockedError()


def _record_failed_otp_session(phone: str) -> None:
    """Increment the failed-session counter; lock if threshold is reached."""
    counter_key = f"otp:failed_sessions:{phone}"
    lock_key    = f"otp:lockout:{phone}"
    window      = settings.OTP_LOCKOUT_WINDOW_MINUTES * 60
    lockout     = settings.OTP_LOCKOUT_DURATION_MINUTES * 60

    try:
        allowed = atomic_rate_limit(
            counter_key,
            settings.OTP_LOCKOUT_FAILED_SESSIONS - 1,
            window,
        )
        if not allowed:
            cache.set(lock_key, "1", timeout=lockout)
            cache.delete(counter_key)
            logger.warning("Phone locked due to repeated OTP failures (masked)")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# OTP send
# ---------------------------------------------------------------------------

def send_otp(phone: str, purpose: str, ip: str) -> OTPRequest:
    """
    Generate and hash an OTP, persist the request, then enqueue the SMS.

    FIX MED-6: The Celery SMS task is dispatched via transaction.on_commit
    so the OTPRequest row is guaranteed to exist when the worker runs.
    """
    _check_phone_lockout(phone)
    _check_otp_rate_limits(phone, ip)

    otp       = generate_otp()
    timestamp = utcnow().isoformat()
    otp_hash  = hash_otp(otp, phone, timestamp)
    expires_at = utcnow() + tz.timedelta(minutes=settings.OTP_EXPIRY_MINUTES)

    otp_request = OTPRequest.objects.create(
        phone_number=phone,
        otp_hash=otp_hash,
        otp_timestamp=timestamp,
        purpose=purpose,
        expires_at=expires_at,
        ip_address=ip,
    )

    # FIX MED-6: defer dispatch until the transaction commits so a rollback
    # cannot produce an unredeemable OTP in the SMS inbox.
    _schedule_otp_dispatch(phone, otp, otp_request.id)
    return otp_request


def _schedule_otp_dispatch(phone: str, otp: str, request_id: uuid.UUID) -> None:
    """
    Schedule OTP delivery after the current transaction commits.

    In development/test, log to console immediately (no transaction boundary).
    """
    if getattr(settings, "OTP_CONSOLE_OUTPUT", False):
        logger.info(
            "[DEV ONLY] OTP for request %s: %s — NEVER log this in production",
            request_id, otp,
        )
        return

    req_id_str = str(request_id)
    phone_str  = str(phone)
    otp_str    = str(otp)

    # FIX MED-6: on_commit ensures the DB row exists before Celery reads it.
    def _enqueue():
        from apps.authentication.tasks import send_otp_sms
        send_otp_sms.delay(phone_str, otp_str, req_id_str)

    transaction.on_commit(_enqueue)


# ---------------------------------------------------------------------------
# OTP verification
# FIX CRIT-1: wrapped in @transaction.atomic so select_for_update holds a PG
# row-level lock for the entire duration, preventing concurrent bypass.
# ---------------------------------------------------------------------------

@transaction.atomic
def verify_otp(request_id: str, otp_code: str) -> OTPRequest:
    """
    Verify an OTP code against a stored request.

    The transaction + select_for_update guarantees that concurrent verification
    attempts for the same request_id are serialised — only one can decrement
    remaining attempts or mark verified at a time.
    """
    try:
        otp_req = OTPRequest.objects.select_for_update().get(id=request_id)
    except OTPRequest.DoesNotExist:
        # Do not reveal whether request_id is unknown vs OTP wrong.
        raise InvalidOTPError(remaining_attempts=0)

    if otp_req.is_verified:
        raise InvalidOTPError(remaining_attempts=0)

    if otp_req.is_expired:
        raise OTPExpiredError()

    if otp_req.attempts_remaining <= 0:
        _record_failed_otp_session(otp_req.phone_number)
        raise AccountLockedError()

    is_valid = verify_otp_hash(
        otp_code,
        otp_req.phone_number,
        otp_req.otp_timestamp,
        otp_req.otp_hash,
    )

    if not is_valid:
        otp_req.attempt_count += 1
        otp_req.save(update_fields=["attempt_count"])
        remaining = otp_req.attempts_remaining
        if remaining == 0:
            _record_failed_otp_session(otp_req.phone_number)
        raise InvalidOTPError(remaining_attempts=remaining)

    otp_req.verified_at = utcnow()
    otp_req.save(update_fields=["verified_at"])
    return otp_req


# ---------------------------------------------------------------------------
# Token issuance and rotation
# ---------------------------------------------------------------------------

def issue_token_pair(user: User, device: Device) -> tuple[str, str]:
    """Issue a new (access_token, refresh_token) pair and persist the refresh record."""
    access_jti  = str(uuid.uuid4())
    refresh_jti = str(uuid.uuid4())

    access_token  = generate_access_token(str(user.id), str(device.id), access_jti)
    refresh_token = generate_refresh_token(str(user.id), str(device.id), refresh_jti)

    RefreshToken.objects.create(
        jti=refresh_jti,
        user=user,
        device=device,
        token_hash=hash_token(refresh_token),
        expires_at=utcnow() + settings.REFRESH_TOKEN_TTL,
        paired_access_jti=access_jti,  # FIX MED-10: needed to revoke this access token on rotation.
    )

    return access_token, refresh_token


@transaction.atomic
def rotate_refresh_token(raw_refresh_token: str, ip: str) -> tuple[str, str]:
    """
    Single-use refresh token rotation (SRS §5.1.3).

    FIX HIGH-3: On theft detection (re-use of a replaced token), we call
    set_user_revoked_at() so all previously issued access tokens for this user
    are immediately rejected — not just future refresh operations.
    """
    from apps.core.authentication import decode_token
    import hmac as _hmac

    try:
        payload = decode_token(raw_refresh_token)
    except Exception:
        raise TokenRevokedError()

    if payload.get("type") != "refresh":
        raise TokenRevokedError()

    jti        = payload["jti"]
    token_hash = hash_token(raw_refresh_token)

    try:
        stored = RefreshToken.objects.select_for_update().get(jti=jti)
    except RefreshToken.DoesNotExist:
        raise TokenRevokedError()

    # FIX HIGH-3: Theft detected — revoke family AND all access tokens.
    if stored.replaced_by_id is not None or stored.is_revoked:
        _revoke_token_family(stored)
        raise TokenRevokedError()

    if stored.is_expired:
        raise TokenRevokedError()

    if not _hmac.compare_digest(stored.token_hash, token_hash):
        raise TokenRevokedError()

    # Fetch user/device on primary DB to avoid replica routing with FOR UPDATE.
    try:
        stored_user   = User.objects.using("default").get(pk=stored.user_id)
        stored_device = Device.objects.using("default").get(pk=stored.device_id) if stored.device_id else None
    except (User.DoesNotExist, Device.DoesNotExist):
        raise TokenRevokedError()

    if not stored_user.is_active or stored_user.is_platform_banned:
        raise TokenRevokedError()

    new_access_jti  = str(uuid.uuid4())
    new_refresh_jti = str(uuid.uuid4())

    new_access  = generate_access_token(str(stored_user.id), str(stored_device.id if stored_device else ""), new_access_jti)
    new_refresh = generate_refresh_token(str(stored_user.id), str(stored_device.id if stored_device else ""), new_refresh_jti)

    new_stored = RefreshToken.objects.create(
        jti=new_refresh_jti,
        user=stored_user,
        device=stored_device,
        token_hash=hash_token(new_refresh),
        expires_at=utcnow() + settings.REFRESH_TOKEN_TTL,
        ip_address=ip,
        paired_access_jti=new_access_jti,  # FIX MED-10
    )

    stored.replaced_by = new_stored
    stored.revoked_at  = utcnow()
    stored.save(update_fields=["replaced_by", "revoked_at"])

    # FIX MED-10 (post-audit correction): blacklist the access token that was
    # actually issued alongside *this* refresh token (`stored.paired_access_jti`),
    # not the refresh token's own JWT ID (`payload["jti"]`) — those are two
    # independently random UUIDs, and blacklisting the latter was a no-op
    # that never revoked the real outstanding access token. Confirmed live:
    # previously, an access token issued before a refresh-rotation remained
    # valid and usable after the rotation completed.
    remaining_ttl = int(settings.ACCESS_TOKEN_TTL.total_seconds())
    if stored.paired_access_jti:
        blacklist_token(str(stored.paired_access_jti), remaining_ttl)

    return new_access, new_refresh


def _revoke_token_family(token: RefreshToken) -> None:
    """
    FIX HIGH-3: Revoke all refresh tokens AND invalidate all outstanding
    access tokens for this user via the per-user revocation timestamp.
    """
    now = utcnow()
    RefreshToken.objects.filter(user=token.user).update(revoked_at=now)
    # Instantly invalidate all access tokens issued before `now`.
    set_user_revoked_at(str(token.user_id), now.timestamp())
    logger.warning(
        "Token family revoked for user %s (theft detection)", token.user_id
    )


# ---------------------------------------------------------------------------
# Device management
# FIX MED-8: upsert on (user, stable_token), not (user, device_name).
# ---------------------------------------------------------------------------

def get_or_create_device(user: User, device_info: dict, ip: str) -> Device:
    """
    Upsert a Device record using the client-provided stable_token as the key.

    FIX MED-8: stable_token is a UUID4 that the client generates once on first
    install and persists locally.  It is the stable identity of the app
    installation — independent of whatever display name the user gives the device.
    An attacker who steals an OTP cannot hijack an existing device session by
    submitting the same device_name because names are no longer the upsert key.
    """
    stable_token = uuid.UUID(str(device_info["stable_token"]))
    device_name  = device_info["device_name"]
    device_type  = device_info["device_type"]

    device, created = Device.objects.get_or_create(
        user=user,
        stable_token=stable_token,
        defaults={
            "device_name":  device_name,
            "device_type":  device_type,
            "push_token":   device_info.get("push_token"),
            "push_platform": device_info.get("push_platform"),
            "ip_address":   ip,
            "is_active":    True,
        },
    )

    if created:
        active_count = Device.objects.filter(user=user, is_active=True).count()
        if active_count > settings.MAX_DEVICES_PER_USER:
            device.delete()
            raise MaxDevicesReachedError()

    if not created:
        Device.objects.filter(pk=device.pk).update(
            device_name  = device_name,
            device_type  = device_type,
            push_token   = device_info.get("push_token", device.push_token),
            push_platform= device_info.get("push_platform", device.push_platform),
            ip_address   = ip,
            is_active    = True,
        )
        device.refresh_from_db()

    return device


# ---------------------------------------------------------------------------
# Registration / Login
# ---------------------------------------------------------------------------

@transaction.atomic
def register_user(phone: str, full_name: str, ip: str) -> OTPRequest:
    """Step 1 of registration: validate phone, send OTP."""
    if User.objects.filter(phone_number=phone, is_active=True).exists():
        raise PhoneAlreadyRegisteredError()
    return send_otp(phone, OTPRequest.Purpose.REGISTER, ip)


@transaction.atomic
def complete_registration(
    otp_request: OTPRequest,
    full_name: str,
    device_info: dict,
    ip: str,
) -> tuple[User, Device, str, str]:
    """
    Step 2 of registration: create User + profile + privacy settings + device.

    FIX LOW-1: full_name is now an explicit parameter (was read from a
    non-existent otp_request.metadata attribute, silently producing empty names).
    """
    phone = otp_request.phone_number

    if User.objects.filter(phone_number=phone, is_active=True).exists():
        raise PhoneAlreadyRegisteredError()

    # FIX MED-11 (post-audit correction): strip_html_chars() existed but was
    # previously only applied to contact nicknames (FIX INFO-7) — every
    # other free-text identity field (full_name here; username, group
    # name/description, about — see accounts/views.py, groups/views.py) was
    # stored raw. The current web frontend happens to render all of these
    # through plain JSX text interpolation (auto-escaped) rather than
    # dangerouslySetInnerHTML, so there's no live XSS via this gap today —
    # but the API itself should be safe by construction for any client,
    # present or future, that doesn't happen to get that right.
    from apps.core.utils import strip_html_chars

    user = User.objects.create_user(
        phone_number=phone,
        full_name=strip_html_chars(full_name.strip())[:100],
        phone_verified=True,
    )
    UserProfile.objects.create(user=user)
    PrivacySettings.objects.create(user=user)

    device              = get_or_create_device(user, device_info, ip)
    access_token, refresh_token = issue_token_pair(user, device)

    User.objects.filter(pk=user.pk).update(last_active=utcnow())
    return user, device, access_token, refresh_token


def initiate_login(phone: str, ip: str) -> OTPRequest:
    """
    Initiate login for an existing user.

    NOTE on user enumeration (D1, QA pass): this endpoint necessarily
    reveals whether `phone` is registered (404 UserNotFoundError vs 200) --
    an attempted fix that made this always return 200 was found, live, to
    break new-user registration entirely: the login page's decision to
    branch into the name-collection step *before* sending an OTP depends
    structurally on this exact 404 signal (see src/app/(auth)/login/page.tsx).
    Closing the enumeration gap correctly needs a real auth-flow change --
    collecting the display name *after* OTP verification (proving phone
    control) instead of before, for both new and returning users alike --
    not a one-line change to this function. That's a larger, riskier
    change than is safe to make as a drive-by fix; documented here as a
    known, accepted trade-off rather than shipping a fix that silently
    disables registration. See qa_report.md, D1, for the full writeup and
    the recommended redesign for a future dedicated pass.
    """
    try:
        user = User.objects.get(phone_number=phone, is_active=True)
    except User.DoesNotExist:
        raise UserNotFoundError()

    if user.is_platform_banned:
        raise AccountBannedError()

    return send_otp(phone, OTPRequest.Purpose.LOGIN, ip)


@transaction.atomic
def complete_login(
    otp_request: OTPRequest,
    device_info: dict,
    ip: str,
) -> tuple[User, Device, str, str]:
    """
    Complete login after OTP verification.

    The DoesNotExist->UserNotFoundError guard here is defensive (a TOCTOU
    safety net for the rare case where the account is deleted between
    initiate_login()'s existence check and OTP verification) rather than
    the primary existence check, which still lives in initiate_login().
    """
    try:
        user = User.objects.get(phone_number=otp_request.phone_number, is_active=True)
    except User.DoesNotExist:
        raise UserNotFoundError()

    if user.is_platform_banned:
        raise AccountBannedError()

    device              = get_or_create_device(user, device_info, ip)
    access_token, refresh_token = issue_token_pair(user, device)
    User.objects.filter(pk=user.pk).update(last_active=utcnow())
    return user, device, access_token, refresh_token


# ---------------------------------------------------------------------------
# Session revocation
# ---------------------------------------------------------------------------

def revoke_device_session(user: User, device_id: str, current_device_id: str | None = None) -> None:
    """Revoke a specific device session."""
    try:
        device = Device.objects.get(id=device_id, user=user, is_active=True)
    except Device.DoesNotExist:
        raise UserNotFoundError(detail="Device session not found.")

    if str(device.id) == str(current_device_id):
        raise ValueError("Use /auth/logout to revoke the current session.")

    _deactivate_device(device, user)


def revoke_all_sessions(user: User) -> None:
    """
    FIX LOW-2: Revoke all sessions with bulk DB updates and a single
    WS broadcast instead of an O(N) per-device loop.
    """
    now = utcnow()
    device_ids = list(
        Device.objects.filter(user=user, is_active=True).values_list("id", flat=True)
    )
    if not device_ids:
        return

    Device.objects.filter(id__in=device_ids).update(is_active=False)
    RefreshToken.objects.filter(
        device_id__in=device_ids, revoked_at__isnull=True
    ).update(revoked_at=now)

    # Invalidate all outstanding access tokens instantly.
    set_user_revoked_at(str(user.id), now.timestamp())

    # Single group broadcast to close all WebSocket connections.
    try:
        from channels.layers import get_channel_layer
        from asgiref.sync import async_to_sync
        layer = get_channel_layer()
        if layer:
            async_to_sync(layer.group_send)(
                f"user_{user.id}",
                {"type": "session_revoked", "device_id": "all"},
            )
    except Exception:
        logger.warning("Could not broadcast session_revoked for user %s", user.id)


def _deactivate_device(device: Device, user: User) -> None:
    """Deactivate a single device and revoke its refresh tokens."""
    now = utcnow()
    Device.objects.filter(pk=device.pk).update(is_active=False)
    RefreshToken.objects.filter(device=device, revoked_at__isnull=True).update(revoked_at=now)

    try:
        from channels.layers import get_channel_layer
        from asgiref.sync import async_to_sync
        layer = get_channel_layer()
        if layer:
            async_to_sync(layer.group_send)(
                f"user_{user.id}",
                {"type": "session_revoked", "device_id": str(device.id)},
            )
    except Exception:
        logger.warning("Could not send session_revoked WS event for device %s", device.id)


# ---------------------------------------------------------------------------
# WebSocket ticket (FIX HIGH-1)
# ---------------------------------------------------------------------------

_WS_TICKET_TTL = 30  # seconds — single-use, very short-lived


def issue_ws_ticket(user: User, device_id: str) -> str:
    """
    Issue a short-lived (30 s), single-use opaque ticket for WebSocket auth.

    The ticket is stored in Redis keyed by a 256-bit random token.
    The WS middleware redeems it on connection — deleting the key so it
    cannot be reused.  The JWT access token never appears in a URL.

    FIX QA-D42 (post-QA-pass correction, critical): this previously used
    Django's cache.set(), which django-redis transparently stores under a
    version-prefixed key (e.g. ":1:ws_ticket:<token>", confirmed live via
    `redis-cli KEYS`), while redeem_ws_ticket() below reads via the raw
    Redis client's getdel() (needed for atomic single-use semantics),
    which looks for the *unprefixed* key. These can never match: every
    WebSocket connection's ticket redemption failed, unconditionally,
    since this feature was introduced -- meaning the entire "production"
    WS authentication path (`?ticket=...`, the only path the frontend has
    ever used) has never actually let a single connection through.
    Confirmed by issuing and immediately redeeming a ticket in the same
    process and observing None. Switched to the raw client for both
    operations so they address the same key.
    """
    import secrets
    token = secrets.token_urlsafe(32)  # 256 bits of entropy
    key = f"ws_ticket:{token}"
    try:
        redis_client = cache.client.get_client()
        redis_client.set(key, f"{user.id}:{device_id}", ex=_WS_TICKET_TTL)
    except AttributeError:
        # Non-Redis backend (tests) — redeem_ws_ticket() falls back to the
        # same cache.get()/cache.delete() pair in this case, so a plain
        # cache.set() here (unprefixed from *this* backend's perspective)
        # is consistent with that fallback path.
        cache.set(key, f"{user.id}:{device_id}", timeout=_WS_TICKET_TTL)
    return token


def redeem_ws_ticket(ticket: str) -> tuple[str, str] | None:
    """
    Redeem a WebSocket ticket.  Returns (user_id, device_id) or None.

    FIX HIGH-1: Atomic get-and-delete (Redis GETDEL) ensures single-use.
    Falls back to get+delete for non-Redis cache backends.
    """
    key = f"ws_ticket:{ticket}"
    try:
        redis_client = cache.client.get_client()
        value = redis_client.getdel(key)
        if value is None:
            return None
        if isinstance(value, bytes):
            value = value.decode()
    except AttributeError:
        # Non-Redis backend (tests) — get then delete.
        value = cache.get(key)
        if value is None:
            return None
        cache.delete(key)

    parts = value.split(":", 1)
    if len(parts) != 2:
        return None
    return parts[0], parts[1]
