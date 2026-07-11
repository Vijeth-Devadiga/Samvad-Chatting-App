"""
WebSocket JWT/ticket authentication middleware.

FIX HIGH-1: Accepts a short-lived opaque *ticket* (from POST /auth/ws-ticket)
in ?ticket=<token> instead of the raw JWT access token.

The ticket is redeemed atomically (single-use Redis GETDEL) so it cannot be
replayed.  The JWT never appears in any server access log.

Falls back to ?token=<jwt> only in development (OTP_CONSOLE_OUTPUT=True) for
tooling convenience.
"""
from __future__ import annotations
import logging
from urllib.parse import parse_qs
from channels.middleware import BaseMiddleware
from channels.db import database_sync_to_async
from django.conf import settings

logger = logging.getLogger("samvad.ws.middleware")


@database_sync_to_async
def _get_user_from_ticket(ticket: str):
    """
    FIX HIGH-1: Redeem a single-use WS ticket and return the User.
    Returns None if the ticket is invalid, expired, or already used.
    """
    from apps.authentication.services import redeem_ws_ticket
    from apps.accounts.models import User

    result = redeem_ws_ticket(ticket)
    if result is None:
        logger.warning("WS ticket redemption failed (invalid/expired/replayed)")
        return None

    user_id, device_id = result
    try:
        user = User.objects.select_related("profile", "privacy_settings").get(
            id=user_id, is_active=True, is_platform_banned=False
        )
        user._ws_device_id = device_id   # stash for consumer use
        return user
    except User.DoesNotExist:
        return None


@database_sync_to_async
def _get_user_from_jwt(token: str):
    """
    Development-only fallback: validate a raw JWT Bearer token.
    Disabled in production (OTP_CONSOLE_OUTPUT must be True to use this path).
    """
    if not getattr(settings, "OTP_CONSOLE_OUTPUT", False):
        logger.error(
            "Attempted raw-JWT WS auth in a non-dev environment — rejecting. "
            "Clients must use /auth/ws-ticket."
        )
        return None

    try:
        from apps.core.authentication import decode_token, is_token_blacklisted, get_user_revoked_at
        from apps.accounts.models import User

        payload = decode_token(token)
        if payload.get("type") != "access":
            return None
        if is_token_blacklisted(payload["jti"]):
            return None

        revoked_at = get_user_revoked_at(payload["sub"])
        if revoked_at is not None and payload.get("iat", 0) <= revoked_at:
            return None

        user = User.objects.select_related("profile", "privacy_settings").get(
            id=payload["sub"], is_active=True, is_platform_banned=False
        )
        user._ws_device_id = payload.get("device_id", "")
        return user
    except Exception as exc:
        logger.debug("WS JWT auth failed: %s", exc)
        return None


class JWTAuthMiddleware(BaseMiddleware):
    """
    Extract authentication credentials from the WebSocket query string.

    Priority:
      1. ?ticket=<opaque>  — production path (FIX HIGH-1)
      2. ?token=<jwt>      — development fallback only
    """

    async def __call__(self, scope, receive, send):
        query_string = scope.get("query_string", b"").decode()
        params       = parse_qs(query_string)

        scope["user"]          = None
        scope["ws_device_id"]  = ""

        ticket = params.get("ticket", [None])[0]
        token  = params.get("token",  [None])[0]

        if ticket:
            user = await _get_user_from_ticket(ticket)
        elif token:
            user = await _get_user_from_jwt(token)
        else:
            user = None

        if user is not None:
            scope["user"]         = user
            scope["ws_device_id"] = getattr(user, "_ws_device_id", "")

        return await super().__call__(scope, receive, send)
