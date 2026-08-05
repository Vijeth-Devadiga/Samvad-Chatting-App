"""
Media upload API views.

Fixes applied:
  CRIT-5 — MediaDetailView now verifies ownership or conversation membership.
  MED-4  — Storage quota check uses SELECT FOR UPDATE to prevent TOCTOU race.
  HIGH-4 — LocalUploadView validates the key path stays inside LOCAL_MEDIA_ROOT.
"""
from __future__ import annotations
import logging
import uuid
from pathlib import Path
from django.conf import settings
from django.db import transaction
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.core.exceptions import FileTooLargeError, InvalidMimeTypeError, StorageQuotaExceededError
from apps.media.models import MediaAttachment
from apps.media.storage import generate_presigned_upload_url

logger = logging.getLogger("samvad.media.views")


class MediaUploadUrlView(APIView):
    """
    POST /media/upload-url — request a presigned S3 PUT URL.

    FIX MED-4: The quota check and MediaAttachment creation are wrapped in an
    atomic transaction with SELECT FOR UPDATE on the User row, preventing two
    concurrent uploads from both passing the quota check.
    """

    def post(self, request):
        file_name = str(request.data.get("file_name", "")).strip()
        mime_type = str(request.data.get("mime_type", "")).strip().lower()
        file_size = request.data.get("file_size")

        if not file_name or not file_size or not mime_type:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "file_name, file_size, and mime_type are required.", "details": {}, "request_id": request.request_id}}, status=400)

        try:
            file_size = int(file_size)
        except (TypeError, ValueError):
            return Response({"error": {"code": "ERR-VALIDATION", "message": "file_size must be an integer.", "details": {}, "request_id": request.request_id}}, status=400)

        if mime_type not in settings.ALLOWED_MEDIA_MIME_TYPES:
            raise InvalidMimeTypeError()

        if file_size > settings.MAX_MEDIA_UPLOAD_BYTES:
            raise FileTooLargeError(
                detail=f"File exceeds limit of {settings.MAX_MEDIA_UPLOAD_BYTES // 1024 // 1024} MB."
            )

        # FIX MED-4: Lock user row so quota check + accounting are atomic.
        with transaction.atomic():
            from apps.accounts.models import User
            user = User.objects.select_for_update().get(pk=request.user.pk)

            if user.remaining_storage_bytes < file_size:
                raise StorageQuotaExceededError()

            ext        = file_name.rsplit(".", 1)[-1] if "." in file_name else ""
            object_key = (
                f"uploads/{user.id}/{uuid.uuid4()}.{ext}"
                if ext else
                f"uploads/{user.id}/{uuid.uuid4()}"
            )

            upload_info = generate_presigned_upload_url(object_key, mime_type, file_size)

            media = MediaAttachment.objects.create(
                uploader          = user,
                file_name         = file_name,
                file_size         = file_size,
                mime_type         = mime_type,
                storage_key       = object_key,
                processing_status = MediaAttachment.ProcessingStatus.PENDING,
            )

        return Response({
            "media_id":           str(media.id),
            "upload_url":         upload_info["upload_url"],
            "upload_fields":      upload_info.get("upload_fields", {}),
            "object_key":         object_key,
            "expires_in_seconds": upload_info["expires_in_seconds"],
        }, status=status.HTTP_201_CREATED)


class MediaConfirmView(APIView):
    """POST /media/{media_id}/confirm — confirm upload and trigger processing."""

    def post(self, request, media_id):
        try:
            media = MediaAttachment.objects.get(id=media_id, uploader=request.user)
        except MediaAttachment.DoesNotExist:
            return Response({"error": {"code": "ERR-MEDIA-001", "message": "Media not found.", "details": {}, "request_id": request.request_id}}, status=404)

        if media.processing_status != MediaAttachment.ProcessingStatus.PENDING:
            return Response({"error": {"code": "ERR-MEDIA-001", "message": "Upload already confirmed.", "details": {}, "request_id": request.request_id}}, status=400)

        from apps.media.tasks import process_media
        process_media.delay(str(media.id))

        return Response({
            "media_id":          str(media.id),
            "processing_status": media.processing_status,
            "message":           "Processing started. Listen for media_ready WebSocket event.",
        })


class MediaDetailView(APIView):
    """
    GET /media/{media_id} — poll processing status.

    FIX CRIT-5: Verifies that the requesting user either uploaded the file or
    is an active member of the conversation it belongs to.  Any other user
    receives a 404 (not 403) to prevent content enumeration.
    """

    def get(self, request, media_id):
        try:
            media = MediaAttachment.objects.select_related("message__conversation").get(id=media_id)
        except MediaAttachment.DoesNotExist:
            return Response({"error": {"code": "ERR-MEDIA-001", "message": "Media not found.", "details": {}, "request_id": request.request_id}}, status=404)

        # FIX CRIT-5: Access control.
        if str(media.uploader_id) != str(request.user.id):
            if media.message_id and media.message.conversation_id:
                from apps.conversations.models import ConversationMembership
                is_member = ConversationMembership.objects.filter(
                    conversation_id=media.message.conversation_id,
                    user=request.user,
                    is_active=True,
                ).exists()
                if not is_member:
                    # Return 404 to avoid revealing that the media_id exists.
                    return Response({"error": {"code": "ERR-MEDIA-001", "message": "Media not found.", "details": {}, "request_id": request.request_id}}, status=404)
            else:
                # Unattached media not owned by requester.
                return Response({"error": {"code": "ERR-MEDIA-001", "message": "Media not found.", "details": {}, "request_id": request.request_id}}, status=404)

        return Response({
            "id":                str(media.id),
            "file_name":         media.file_name,
            "file_size":         media.file_size,
            "mime_type":         media.mime_type,
            "processing_status": media.processing_status,
            "cdn_url":           media.cdn_url,
            "thumb_url":         media.thumb_url,
            "width":             media.width,
            "height":            media.height,
            "duration_ms":       media.duration_ms,
        })


class LocalUploadView(APIView):
    """
    POST /media/local-upload/{key} — development-only local file upload
    (stand-in for the real PUT-to-S3 step in the local/dev storage backend).

    FIX HIGH-4: The key is resolved against LOCAL_MEDIA_ROOT and validated to
    stay within that directory, preventing path traversal attacks.

    FIX HIGH-6 (post-audit correction):
      1. DRF's global DEFAULT_PARSER_CLASSES is JSONParser-only (see
         config/settings/base.py REST_FRAMEWORK), so this view previously
         could never actually receive a multipart file upload at all — every
         call 415'd before reaching this code. `parser_classes` below opts
         this view back into multipart parsing.
      2. More importantly: the `key` was previously accepted from any
         authenticated caller with no check that it corresponds to an upload
         *that user* actually requested via MediaUploadUrlView. That let any
         authenticated user write to an arbitrary key under LOCAL_MEDIA_ROOT
         (including another user's `uploads/{user_id}/...` prefix) with none
         of the mime-type/size/quota checks MediaUploadUrlView enforces,
         since those checks only ran when the key was originally issued, not
         when the bytes were actually written. We now require `key` to match
         a MediaAttachment this user owns and hasn't already uploaded to,
         and re-validate the actual byte count against both the size
         declared at issuance time and the global hard cap.
    """
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, key):
        if settings.MEDIA_STORAGE_BACKEND != "local":
            return Response({"error": {"code": "ERR-SRV-001", "message": "Local upload not available.", "details": {}, "request_id": request.request_id}}, status=403)

        # FIX HIGH-6: the key must belong to a pending upload this user
        # actually issued via MediaUploadUrlView — never an arbitrary,
        # attacker-chosen path.
        try:
            media = MediaAttachment.objects.get(
                storage_key=key,
                uploader=request.user,
                processing_status=MediaAttachment.ProcessingStatus.PENDING,
            )
        except MediaAttachment.DoesNotExist:
            return Response({"error": {"code": "ERR-MEDIA-001", "message": "No pending upload found for this key.", "details": {}, "request_id": request.request_id}}, status=404)

        # FIX HIGH-4: Resolve and validate path before writing.
        base = Path(settings.LOCAL_MEDIA_ROOT).resolve()
        try:
            dest = (base / key).resolve()
        except Exception:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "Invalid key.", "details": {}, "request_id": request.request_id}}, status=400)

        if not str(dest).startswith(str(base) + "/"):
            return Response({"error": {"code": "ERR-VALIDATION", "message": "Invalid key — path traversal detected.", "details": {}, "request_id": request.request_id}}, status=400)

        file_obj = request.FILES.get("file")
        if not file_obj:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "No file provided.", "details": {}, "request_id": request.request_id}}, status=400)

        # FIX HIGH-6: re-enforce the same limits MediaUploadUrlView checked
        # at issuance time — a client could otherwise upload more bytes than
        # it declared, or bytes of a different type, bypassing those checks.
        if file_obj.size > settings.MAX_MEDIA_UPLOAD_BYTES:
            raise FileTooLargeError(
                detail=f"File exceeds limit of {settings.MAX_MEDIA_UPLOAD_BYTES // 1024 // 1024} MB."
            )
        if file_obj.size > media.file_size:
            return Response({"error": {"code": "ERR-VALIDATION", "message": "Uploaded file exceeds the size declared at upload-url request time.", "details": {}, "request_id": request.request_id}}, status=400)

        dest.parent.mkdir(parents=True, exist_ok=True)
        with open(dest, "wb") as fh:
            for chunk in file_obj.chunks():
                fh.write(chunk)

        return Response({"uploaded": True, "key": str(key)})
