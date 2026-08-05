"""User profile and privacy settings views (B3 — SRS §6.2, §15)."""
from __future__ import annotations
import re
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounts.models import User, UserProfile
from apps.authentication.serializers import serialize_user_profile
from apps.core.exceptions import UserNotFoundError, UsernameTakenError, SelfActionError
from apps.core.utils import strip_html_chars
from apps.privacy.models import PrivacySettings, apply_privacy_filter


class MeView(APIView):
    """GET/PATCH /users/me — own profile."""

    def get(self, request):
        user = request.user
        vis = {"last_seen": True, "profile_photo": True, "about": True, "online_status": True}
        return Response(serialize_user_profile(user, viewer=user, visibility=vis, is_self=True))

    def patch(self, request):
        user = request.user
        data = request.data

        if "full_name" in data:
            # FIX MED-11: sanitize free-text identity fields uniformly (see
            # apps/authentication/services.py complete_registration for the
            # full rationale — this was previously the one place a user's
            # full_name could be changed to raw, unsanitized HTML/script
            # after registration).
            name = strip_html_chars(str(data["full_name"]).strip())
            if len(name) < 2 or len(name) > 100:
                return Response({"error": {"code": "ERR-VALIDATION", "message": "full_name must be 2–100 chars.", "details": {}, "request_id": request.request_id}}, status=400)
            user.full_name = name

        if "username" in data:
            uname = data["username"]
            if uname is not None:
                uname = str(uname).strip()
                if not re.match(r"^[a-zA-Z0-9_]{3,50}$", uname):
                    return Response({"error": {"code": "ERR-VALIDATION", "message": "Invalid username format.", "details": {}, "request_id": request.request_id}}, status=400)
                if User.objects.filter(username__iexact=uname).exclude(id=user.id).exists():
                    raise UsernameTakenError()
                user.username = uname.lower()
            else:
                user.username = None
        user.save()

        if "about" in data:
            profile, _ = UserProfile.objects.get_or_create(user=user)
            about = strip_html_chars(str(data["about"]))[:500]  # FIX MED-11
            profile.about = about
            profile.save(update_fields=["about", "updated_at"])

        vis = {"last_seen": True, "profile_photo": True, "about": True, "online_status": True}
        return Response(serialize_user_profile(user, viewer=user, visibility=vis, is_self=True))


class UserDetailView(APIView):
    """GET /users/{id} — another user's profile, filtered by privacy."""

    def get(self, request, user_id):
        if str(user_id) == str(request.user.id):
            raise SelfActionError(detail="Use /users/me for your own profile.")

        try:
            target = User.objects.select_related("profile", "privacy_settings").get(
                id=user_id, is_active=True
            )
        except User.DoesNotExist:
            raise UserNotFoundError()

        vis = apply_privacy_filter(request.user, target)
        return Response(serialize_user_profile(target, viewer=request.user, visibility=vis))


class StorageUsageView(APIView):
    """GET /users/me/storage — storage quota status."""

    def get(self, request):
        user = request.user
        used = user.storage_used_bytes
        quota = user.storage_quota_bytes
        pct = round(used / quota * 100, 2) if quota > 0 else 0
        return Response({"used_bytes": used, "quota_bytes": quota, "percentage": pct})


class PrivacySettingsView(APIView):
    """GET/PATCH /users/me/privacy — privacy settings."""

    VALID_VISIBILITY = {"everyone", "contacts", "nobody"}
    VALID_MSG_STRANGERS = {"allow", "block", "request"}

    def get(self, request):
        ps, _ = PrivacySettings.objects.get_or_create(user=request.user)
        return Response(self._serialize(ps))

    def patch(self, request):
        ps, _ = PrivacySettings.objects.get_or_create(user=request.user)
        data = request.data
        visibility_fields = [
            "last_seen_visibility", "profile_photo_visibility", "about_visibility", "groups_add_permission",
        ]
        bool_fields = ["read_receipts_enabled", "typing_indicators_enabled", "online_status_visible"]

        for field in visibility_fields:
            if field in data:
                val = data[field]
                if val not in self.VALID_VISIBILITY:
                    return Response({"error": {"code": "ERR-VALIDATION", "message": f"Invalid value for {field}.", "details": {}, "request_id": request.request_id}}, status=400)
                setattr(ps, field, val)

        for field in bool_fields:
            if field in data:
                setattr(ps, field, bool(data[field]))

        if "message_from_strangers" in data:
            val = data["message_from_strangers"]
            if val not in self.VALID_MSG_STRANGERS:
                return Response({"error": {"code": "ERR-VALIDATION", "message": "Invalid message_from_strangers value.", "details": {}, "request_id": request.request_id}}, status=400)
            ps.message_from_strangers = val

        ps.save()
        # Invalidate cache
        from django.core.cache import cache
        cache.delete(f"user:{request.user.id}:privacy")
        return Response(self._serialize(ps))

    def _serialize(self, ps):
        return {
            "last_seen_visibility": ps.last_seen_visibility,
            "profile_photo_visibility": ps.profile_photo_visibility,
            "about_visibility": ps.about_visibility,
            "read_receipts_enabled": ps.read_receipts_enabled,
            "typing_indicators_enabled": ps.typing_indicators_enabled,
            "online_status_visible": ps.online_status_visible,
            "groups_add_permission": ps.groups_add_permission,
            "message_from_strangers": ps.message_from_strangers,
        }
