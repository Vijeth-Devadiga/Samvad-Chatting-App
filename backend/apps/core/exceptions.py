"""
Samvad standard error envelope (SRS §19.2).

Every API error is returned as:
    {
        "error": {
            "code": "ERR-XXX-000",
            "message": "Human-readable string",
            "details": {},
            "request_id": "uuid"
        }
    }
"""
from __future__ import annotations

import logging

from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler

logger = logging.getLogger("samvad.core")


class SamvadAPIError(APIException):
    """
    Base class for all Samvad domain errors.

    Subclasses declare their own `error_code`, `status_code`, and
    `default_detail`.  The response shape is always the standard envelope.
    """

    error_code: str = "ERR-SRV-001"
    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail: str = "An unexpected error occurred."

    def __init__(self, detail: str | None = None, extra: dict | None = None):
        self.detail = detail or self.default_detail
        self.extra = extra or {}


# ---------------------------------------------------------------------------
# Auth errors
# ---------------------------------------------------------------------------

class InvalidPhoneNumberError(SamvadAPIError):
    error_code = "ERR-AUTH-001"
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Invalid phone number format."


class InvalidOTPError(SamvadAPIError):
    error_code = "ERR-AUTH-002"
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Invalid OTP."

    def __init__(self, remaining_attempts: int):
        super().__init__(
            detail=f"Invalid OTP. {remaining_attempts} attempt(s) remaining.",
            extra={"remaining_attempts": remaining_attempts},
        )


class OTPExpiredError(SamvadAPIError):
    error_code = "ERR-AUTH-003"
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "OTP has expired."


class OTPRateLimitError(SamvadAPIError):
    error_code = "ERR-AUTH-004"
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_detail = "OTP rate limit exceeded. Please wait before requesting another."


class TokenRevokedError(SamvadAPIError):
    error_code = "ERR-AUTH-005"
    status_code = status.HTTP_401_UNAUTHORIZED
    default_detail = "Token has been revoked."


class TokenExpiredError(SamvadAPIError):
    error_code = "ERR-AUTH-006"
    status_code = status.HTTP_401_UNAUTHORIZED
    default_detail = "Token has expired."


class AccountSuspendedError(SamvadAPIError):
    error_code = "ERR-AUTH-007"
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Your account has been suspended."


class AccountBannedError(SamvadAPIError):
    error_code = "ERR-AUTH-008"
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Your account has been permanently banned."


class PhoneAlreadyRegisteredError(SamvadAPIError):
    error_code = "ERR-AUTH-009"
    status_code = status.HTTP_409_CONFLICT
    default_detail = "This phone number is already associated with an active account."


class AccountLockedError(SamvadAPIError):
    error_code = "ERR-AUTH-010"
    status_code = status.HTTP_423_LOCKED
    default_detail = "Account locked due to too many failed OTP attempts."


# ---------------------------------------------------------------------------
# User errors
# ---------------------------------------------------------------------------

class UserNotFoundError(SamvadAPIError):
    error_code = "ERR-USR-001"
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "User not found."


class UsernameTakenError(SamvadAPIError):
    error_code = "ERR-USR-002"
    status_code = status.HTTP_409_CONFLICT
    default_detail = "This username is already taken."


class SelfActionError(SamvadAPIError):
    error_code = "ERR-USR-003"
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "You cannot perform this action on yourself."


# ---------------------------------------------------------------------------
# Conversation errors
# ---------------------------------------------------------------------------

class ConversationNotFoundError(SamvadAPIError):
    error_code = "ERR-CONV-001"
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Conversation not found."


class NotConversationMemberError(SamvadAPIError):
    error_code = "ERR-CONV-002"
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "You are not a member of this conversation."


class ConversationAlreadyExistsError(SamvadAPIError):
    error_code = "ERR-CONV-003"
    status_code = status.HTTP_409_CONFLICT
    default_detail = "A conversation between these users already exists."


# ---------------------------------------------------------------------------
# Message errors
# ---------------------------------------------------------------------------

class MessageNotFoundError(SamvadAPIError):
    error_code = "ERR-MSG-001"
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Message not found."


class MessageDeleteWindowExpiredError(SamvadAPIError):
    error_code = "ERR-MSG-002"
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "The time window to delete this message for everyone has passed."


class AdminOnlySendError(SamvadAPIError):
    error_code = "ERR-MSG-003"
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Only admins can send messages in this group."


class DuplicateIdempotencyKeyError(SamvadAPIError):
    error_code = "ERR-MSG-004"
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Duplicate message — this idempotency key was already used."


class UserBlockedError(SamvadAPIError):
    error_code = "ERR-MSG-005"
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "You cannot send messages to this user."


# ---------------------------------------------------------------------------
# Group errors
# ---------------------------------------------------------------------------

class GroupNotFoundError(SamvadAPIError):
    error_code = "ERR-GRP-001"
    status_code = status.HTTP_404_NOT_FOUND
    default_detail = "Group not found."


class InsufficientGroupPermissionsError(SamvadAPIError):
    error_code = "ERR-GRP-002"
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "You do not have sufficient permissions in this group."


class GroupFullError(SamvadAPIError):
    error_code = "ERR-GRP-003"
    status_code = status.HTTP_409_CONFLICT
    default_detail = "This group has reached its maximum member limit."


class InvalidInviteLinkError(SamvadAPIError):
    error_code = "ERR-GRP-004"
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "This invite link is invalid or has expired."


# ---------------------------------------------------------------------------
# Media errors
# ---------------------------------------------------------------------------

class InvalidMimeTypeError(SamvadAPIError):
    error_code = "ERR-MEDIA-001"
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Invalid or unsupported file type."


class StorageQuotaExceededError(SamvadAPIError):
    error_code = "ERR-MEDIA-002"
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_detail = "Storage quota exceeded."


class FileTooLargeError(SamvadAPIError):
    error_code = "ERR-MEDIA-003"
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "File exceeds the maximum allowed size."


class MediaVirusScanFailedError(SamvadAPIError):
    error_code = "ERR-MEDIA-004"
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_detail = "File failed virus scan and cannot be processed."


# ---------------------------------------------------------------------------
# Device errors
# ---------------------------------------------------------------------------

class MaxDevicesReachedError(SamvadAPIError):
    error_code = "ERR-DEV-001"
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Maximum number of device sessions has been reached."


# ---------------------------------------------------------------------------
# Global DRF exception handler
# ---------------------------------------------------------------------------

def samvad_exception_handler(exc: Exception, context: dict) -> Response | None:
    """
    Convert all exceptions to the Samvad error envelope.

    DRF's built-in handler is called first for standard DRF exceptions so
    we get the correct HTTP status; then we reshape the response body.
    """
    request = context.get("request")
    request_id = getattr(request, "request_id", "unknown") if request else "unknown"

    if isinstance(exc, SamvadAPIError):
        logger.warning("API error %s: %s", exc.error_code, exc.detail)
        body = {
            "error": {
                "code": exc.error_code,
                "message": str(exc.detail),
                "details": exc.extra,
                "request_id": str(request_id),
            }
        }
        return Response(body, status=exc.status_code)

    if isinstance(exc, ValidationError):
        body = {
            "error": {
                "code": "ERR-VALIDATION",
                "message": "Request validation failed.",
                "details": exc.detail,
                "request_id": str(request_id),
            }
        }
        return Response(body, status=status.HTTP_400_BAD_REQUEST)

    # For all other exceptions let DRF handle, then re-wrap.
    response = exception_handler(exc, context)
    if response is not None:
        original_data = response.data
        response.data = {
            "error": {
                "code": "ERR-SRV-001",
                "message": str(original_data.get("detail", "An error occurred.")),
                "details": {},
                "request_id": str(request_id),
            }
        }
    return response
