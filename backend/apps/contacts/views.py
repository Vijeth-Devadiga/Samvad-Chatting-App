"""
Contacts and Blocking views.

FIX INFO-7: Contact nickname is sanitised through strip_html_chars()
            before being stored, preventing stored XSS in clients that
            render nickname values as raw HTML.
"""
from __future__ import annotations
import logging
from django.db.models import Q
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounts.models import User
from apps.contacts.models import Block, Contact, ReportedContent
from apps.authentication.serializers import serialize_user_profile
from apps.core.exceptions import SelfActionError, UserNotFoundError
from apps.core.utils import strip_html_chars
from apps.privacy.models import apply_privacy_filter

logger = logging.getLogger("samvad.contacts")


class ContactListView(APIView):
    """GET /contacts — paginated list of contacts."""

    def get(self, request):
        contacts = (
            Contact.objects
            .select_related("contact_user__profile", "contact_user__privacy_settings")
            .filter(owner=request.user)
            .order_by("contact_user__full_name")
        )
        results = []
        for c in contacts:
            vis  = apply_privacy_filter(request.user, c.contact_user)
            data = serialize_user_profile(c.contact_user, viewer=request.user, visibility=vis)
            data["nickname"]  = c.nickname
            data["added_at"]  = c.created_at.isoformat()
            results.append(data)
        return Response({"items": results, "meta": {"count": len(results)}})


class ContactAddView(APIView):
    """POST /contacts — add a contact by user_id."""

    def post(self, request):
        user_id  = request.data.get("user_id")
        nickname = request.data.get("nickname")

        if not user_id:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "user_id required.", "details": {}, "request_id": request.request_id}}, status=400)

        if str(user_id) == str(request.user.id):
            raise SelfActionError()

        try:
            target = User.objects.get(id=user_id, is_active=True)
        except User.DoesNotExist:
            raise UserNotFoundError()

        if Block.objects.filter(blocker=target, blocked=request.user).exists():
            raise UserNotFoundError()  # Anti-enumeration

        # FIX INFO-7: sanitise nickname before storing.
        if nickname is not None:
            nickname = strip_html_chars(str(nickname)[:100])

        contact, created = Contact.objects.get_or_create(
            owner=request.user,
            contact_user=target,
            defaults={"nickname": nickname},
        )
        if not created and nickname is not None:
            contact.nickname = nickname
            contact.save(update_fields=["nickname"])

        return Response(
            {"id": str(contact.id), "user_id": str(target.id), "nickname": contact.nickname},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class ContactDeleteView(APIView):
    """
    DELETE /contacts/{user_id} — remove a contact.
    PATCH /contacts/{user_id} — update a contact's nickname.

    FIX QA-D2 (post-QA-pass correction): the frontend has always called
    PATCH here to rename a contact (`updateContactNickname()` in
    frontend/src/lib/api/contacts.ts) but this view only ever implemented
    `delete()` — every nickname-edit attempt was a live 405. Discovered via
    a systematic frontend/backend API-contract cross-check during this QA
    pass, not by exercising the UI feature directly.
    """

    def delete(self, request, user_id):
        deleted, _ = Contact.objects.filter(
            owner=request.user, contact_user_id=user_id
        ).delete()
        if not deleted:
            raise UserNotFoundError(detail="Contact not found.")
        return Response(status=status.HTTP_204_NO_CONTENT)

    def patch(self, request, user_id):
        try:
            contact = Contact.objects.get(owner=request.user, contact_user_id=user_id)
        except Contact.DoesNotExist:
            raise UserNotFoundError(detail="Contact not found.")

        if "nickname" in request.data:
            nickname = request.data["nickname"]
            contact.nickname = strip_html_chars(str(nickname)[:100]) if nickname else None
            contact.save(update_fields=["nickname"])

        vis  = apply_privacy_filter(request.user, contact.contact_user)
        data = serialize_user_profile(contact.contact_user, viewer=request.user, visibility=vis)
        data["nickname"] = contact.nickname
        data["added_at"] = contact.created_at.isoformat()
        return Response(data)


class BulkDiscoverView(APIView):
    """
    POST /contacts/discover/bulk — match hashed phone numbers.

    FIX HIGH-7 (post-audit correction): previously matched against every
    active, phone-verified user with no Block filtering at all, so a user
    who had specifically blocked the requester (in either direction) could
    still be discovered — full_name and user_id revealed — via this
    endpoint. This mirrors the same bidirectional exclusion UserSearchView
    already applies.
    """

    def post(self, request):
        import hashlib
        hashed_phones = request.data.get("hashed_phone_numbers", [])
        if not isinstance(hashed_phones, list) or len(hashed_phones) > 500:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "Provide up to 500 hashed phone numbers.", "details": {}, "request_id": request.request_id}}, status=400)

        hashed_set = set(hashed_phones)
        matched    = []

        # FIX HIGH-7: exclude anyone blocked by, or who has blocked, the requester.
        blocked_pairs = Block.objects.filter(
            Q(blocker=request.user) | Q(blocked=request.user)
        ).values_list("blocker_id", "blocked_id")
        excluded = {str(uid) for pair in blocked_pairs for uid in pair} - {str(request.user.id)}

        users = User.objects.filter(
            is_active=True, phone_verified=True
        ).exclude(id=request.user.id).exclude(id__in=excluded).values("id", "phone_number", "full_name")

        for user in users:
            if hashlib.sha256(user["phone_number"].encode()).hexdigest() in hashed_set:
                matched.append({"user_id": str(user["id"]), "full_name": user["full_name"]})

        return Response({"matches": matched, "count": len(matched)})


class BlockListView(APIView):
    """GET /contacts/blocked — list of blocked users."""

    def get(self, request):
        blocks = Block.objects.select_related("blocked__profile").filter(blocker=request.user)
        return Response({"items": [
            {
                "user_id":    str(b.blocked_id),
                "full_name":  b.blocked.full_name,
                "blocked_at": b.created_at.isoformat(),
            }
            for b in blocks
        ]})


class BlockView(APIView):
    """POST /contacts/block — block a user."""

    def post(self, request):
        user_id = request.data.get("user_id")
        if not user_id:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "user_id required.", "details": {}, "request_id": request.request_id}}, status=400)
        if str(user_id) == str(request.user.id):
            raise SelfActionError()
        try:
            target = User.objects.get(id=user_id, is_active=True)
        except User.DoesNotExist:
            raise UserNotFoundError()

        block, created = Block.objects.get_or_create(blocker=request.user, blocked=target)
        Contact.objects.filter(owner=request.user, contact_user=target).delete()
        return Response(
            {"blocked": True, "user_id": str(target.id)},
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class UnblockView(APIView):
    """DELETE /contacts/block/{user_id} — unblock a user."""

    def delete(self, request, user_id):
        deleted, _ = Block.objects.filter(blocker=request.user, blocked_id=user_id).delete()
        if not deleted:
            raise UserNotFoundError(detail="Block not found.")
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReportView(APIView):
    """POST /contacts/report — file an abuse report."""

    VALID_REASONS       = {"spam", "harassment", "hate_speech", "nsfw", "misinformation", "other"}
    VALID_CONTENT_TYPES = {"message", "profile", "group"}

    def post(self, request):
        data         = request.data
        content_type = data.get("content_type")
        content_id   = data.get("content_id")
        reason       = data.get("reason")

        if content_type not in self.VALID_CONTENT_TYPES:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "Invalid content_type.", "details": {}, "request_id": request.request_id}}, status=400)
        if reason not in self.VALID_REASONS:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "Invalid reason.", "details": {}, "request_id": request.request_id}}, status=400)

        report = ReportedContent.objects.create(
            reporter     = request.user,
            content_type = content_type,
            content_id   = content_id,
            reason       = reason,
            description  = str(data.get("description", ""))[:1000],
        )
        return Response(
            {"report_id": str(report.id), "status": report.status},
            status=status.HTTP_201_CREATED,
        )
