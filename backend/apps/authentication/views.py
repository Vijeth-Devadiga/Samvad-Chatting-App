"""
Authentication API views (SRS §5.1).

FIX HIGH-1: Added POST /auth/ws-ticket endpoint — clients exchange their
             access token for a short-lived (30 s) opaque ticket that is
             passed as ?ticket= in the WebSocket URL.  The JWT never appears
             in any server log.
FIX LOW-1:  full_name is passed explicitly into complete_registration().
"""
from __future__ import annotations
import logging
from django.conf import settings
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.authentication.serializers import (
    LoginRequestSerializer, RegisterRequestSerializer,
    VerifyOTPRequestSerializer, serialize_user_profile,
)
from apps.authentication.services import (
    complete_login, complete_registration, initiate_login, issue_ws_ticket,
    register_user, revoke_all_sessions, revoke_device_session,
    rotate_refresh_token, verify_otp,
)
from apps.authentication.models import OTPRequest
from apps.core.exceptions import TokenRevokedError

logger = logging.getLogger("samvad.auth.views")


def _set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=token,
        max_age=int(settings.REFRESH_TOKEN_TTL.total_seconds()),
        httponly=True,
        secure=not settings.DEBUG,
        samesite="Strict",
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(settings.REFRESH_COOKIE_NAME)


class RegisterView(APIView):
    """POST /auth/register — send OTP to initiate registration."""
    authentication_classes = []
    permission_classes     = [AllowAny]

    def post(self, request):
        ser = RegisterRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data
        ip   = request.META.get("REMOTE_ADDR", "")

        otp_request = register_user(data["phone_number"], data["full_name"], ip)

        # Cache full_name so verify-otp can use it (the OTPRequest has no metadata field).
        from django.core.cache import cache
        cache.set(
            f"reg:{otp_request.id}",
            data["full_name"],
            timeout=settings.OTP_EXPIRY_MINUTES * 60,
        )
        return Response({
            "request_id":        str(otp_request.id),
            "expires_in_seconds": settings.OTP_EXPIRY_MINUTES * 60,
            "message":           "OTP sent to your phone number.",
        })


class LoginView(APIView):
    """POST /auth/login — send OTP to an existing account."""
    authentication_classes = []
    permission_classes     = [AllowAny]

    def post(self, request):
        ser = LoginRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        ip  = request.META.get("REMOTE_ADDR", "")
        otp = initiate_login(ser.validated_data["phone_number"], ip)
        return Response({
            "request_id":        str(otp.id),
            "expires_in_seconds": settings.OTP_EXPIRY_MINUTES * 60,
            "message":           "OTP sent to your phone number.",
        })


class VerifyOTPView(APIView):
    """POST /auth/verify-otp — verify OTP and issue tokens."""
    authentication_classes = []
    permission_classes     = [AllowAny]

    def post(self, request):
        ser = VerifyOTPRequestSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data   = ser.validated_data
        ip     = request.META.get("REMOTE_ADDR", "")
        otp_req = verify_otp(str(data["request_id"]), data["otp"])
        device_info = data["device_info"]

        if otp_req.purpose == OTPRequest.Purpose.REGISTER:
            from django.core.cache import cache
            # FIX LOW-1: full_name is retrieved explicitly, not from a missing attribute.
            full_name = (
                cache.get(f"reg:{otp_req.id}")
                or data.get("full_name", "")
            )
            if not full_name:
                from rest_framework.exceptions import ValidationError
                raise ValidationError({"full_name": "Required for registration."})

            user, device, access_token, refresh_token = complete_registration(
                otp_req, full_name, device_info, ip
            )
            http_status = status.HTTP_201_CREATED
        else:
            user, device, access_token, refresh_token = complete_login(
                otp_req, device_info, ip
            )
            http_status = status.HTTP_200_OK

        vis = {
            "last_seen": True, "profile_photo": True, "about": True,
            "online_status": True, "read_receipts": True,
        }
        response = Response({
            "access_token": access_token,
            "expires_in":   int(settings.ACCESS_TOKEN_TTL.total_seconds()),
            "token_type":   "Bearer",
            "user":         serialize_user_profile(user, viewer=user, visibility=vis, is_self=True),
        }, status=http_status)
        _set_refresh_cookie(response, refresh_token)
        return response


class TokenRefreshView(APIView):
    """POST /auth/token/refresh — rotate refresh token."""
    authentication_classes = []
    permission_classes     = [AllowAny]

    def post(self, request):
        raw_token = request.COOKIES.get(settings.REFRESH_COOKIE_NAME)
        if not raw_token:
            raise TokenRevokedError()
        ip = request.META.get("REMOTE_ADDR", "")
        new_access, new_refresh = rotate_refresh_token(raw_token, ip)
        response = Response({
            "access_token": new_access,
            "expires_in":   int(settings.ACCESS_TOKEN_TTL.total_seconds()),
            "token_type":   "Bearer",
        })
        _set_refresh_cookie(response, new_refresh)
        return response


class WSTicketView(APIView):
    """
    POST /auth/ws-ticket — exchange access token for a 30-second WS ticket.

    FIX HIGH-1: WebSocket connections use an opaque ticket in ?ticket=<token>
    so the JWT access token never appears in server access logs.
    The ticket is single-use and expires in 30 seconds.
    """

    def post(self, request):
        payload   = getattr(request, "auth_payload", {})
        device_id = payload.get("device_id", "")
        ticket    = issue_ws_ticket(request.user, device_id)
        return Response({
            "ticket":          ticket,
            "expires_in_seconds": 30,
        })


class LogoutView(APIView):
    """POST /auth/logout — revoke current device session."""

    def post(self, request):
        payload   = getattr(request, "auth_payload", {})
        device_id = payload.get("device_id")
        jti       = payload.get("jti", "")

        if device_id:
            from apps.accounts.models import Device
            Device.objects.filter(id=device_id, user=request.user).update(is_active=False)

        from apps.authentication.models import RefreshToken
        from apps.core.utils import utcnow
        RefreshToken.objects.filter(
            device_id=device_id, revoked_at__isnull=True
        ).update(revoked_at=utcnow())

        if jti:
            from apps.core.authentication import blacklist_token
            blacklist_token(jti, int(settings.ACCESS_TOKEN_TTL.total_seconds()))

        response = Response(status=status.HTTP_204_NO_CONTENT)
        _clear_refresh_cookie(response)
        return response


class LogoutAllView(APIView):
    """POST /auth/logout-all — revoke all sessions."""

    def post(self, request):
        revoke_all_sessions(request.user)
        response = Response(status=status.HTTP_204_NO_CONTENT)
        _clear_refresh_cookie(response)
        return response


class SessionListView(APIView):
    """GET /auth/sessions — list active device sessions."""

    def get(self, request):
        from apps.accounts.models import Device
        payload           = getattr(request, "auth_payload", {})
        current_device_id = payload.get("device_id")
        devices = Device.objects.filter(user=request.user, is_active=True).order_by("-last_seen")
        return Response({"sessions": [
            {
                "id":          str(d.id),
                "device_name": d.device_name,
                "device_type": d.device_type,
                "last_seen":   d.last_seen.isoformat() if d.last_seen else None,
                "created_at":  d.created_at.isoformat(),
                "is_current":  str(d.id) == str(current_device_id),
                "ip_country":  d.ip_country,
            }
            for d in devices
        ]})


class SessionRevokeView(APIView):
    """DELETE /auth/sessions/{device_id} — revoke a specific session."""

    def delete(self, request, device_id):
        payload           = getattr(request, "auth_payload", {})
        current_device_id = payload.get("device_id")
        if str(device_id) == str(current_device_id):
            return Response({
                "error": {
                    "code": "ERR-SRV-001",
                    "message": "Use /auth/logout to revoke the current session.",
                    "details": {}, "request_id": getattr(request, "request_id", ""),
                }
            }, status=400)
        revoke_device_session(request.user, str(device_id), current_device_id)
        return Response(status=status.HTTP_204_NO_CONTENT)
