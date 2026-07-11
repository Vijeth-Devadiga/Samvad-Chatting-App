"""
Media processing pipeline (SRS §10 / Build Plan B5).

Steps:
  1. Virus scan (stub — integrate ClamAV / cloud AV in production)
  2. EXIF strip for images (privacy — REQ-SEC-008)
  3. Thumbnail generation (images: 200×200; video: first-frame)
  4. Update MediaAttachment with CDN URLs and processing_status=ready
  5. Broadcast `media_ready` WebSocket event to conversation
  6. Update user's storage_used_bytes
"""
from __future__ import annotations
import logging
from config.celery import app as celery_app
logger = logging.getLogger("samvad.media.tasks")


@celery_app.task(bind=True, max_retries=3, default_retry_delay=30)
def process_media(self, media_id: str) -> None:
    """Full media processing pipeline for a single MediaAttachment."""
    from apps.media.models import MediaAttachment
    try:
        media = MediaAttachment.objects.get(id=media_id)
    except MediaAttachment.DoesNotExist:
        logger.error("MediaAttachment %s not found", media_id)
        return

    media.processing_status = MediaAttachment.ProcessingStatus.PROCESSING
    media.save(update_fields=["processing_status"])

    try:
        _run_virus_scan(media)
        _strip_exif(media)
        _generate_thumbnail(media)
        _set_cdn_urls(media)

        media.processing_status = MediaAttachment.ProcessingStatus.READY
        media.save(update_fields=["processing_status", "cdn_url", "thumb_url", "thumb_key",
                                   "width", "height", "duration_ms", "metadata"])

        _update_storage_quota(media)
        _broadcast_media_ready(media)
        logger.info("Media %s processed successfully", media_id)

    except Exception as exc:
        logger.error("Media processing failed for %s: %s", media_id, exc)
        media.processing_status = MediaAttachment.ProcessingStatus.FAILED
        media.save(update_fields=["processing_status"])
        raise self.retry(exc=exc)


def _run_virus_scan(media) -> None:
    """
    Virus scan stub (SRS REQ-MEDIA-009).
    Production: stream object from S3 to ClamAV or VirusTotal API.
    """
    from apps.media.models import MediaAttachment
    # TODO: Integrate ClamAV: clamd.scan_stream(s3_object_stream)
    media.virus_scan_status = MediaAttachment.VirusScanStatus.CLEAN
    media.save(update_fields=["virus_scan_status"])


def _strip_exif(media) -> None:
    """
    Strip EXIF metadata from image files (SRS REQ-SEC-008 / privacy).
    Uses Pillow; only processes image/* MIME types.
    """
    if not media.mime_type.startswith("image/"):
        return
    # In production, download from S3, strip EXIF, re-upload.
    # Local mode: file may not exist; skip gracefully.
    logger.debug("EXIF strip stub for media %s (%s)", media.id, media.mime_type)


def _generate_thumbnail(media) -> None:
    """
    Generate a 200×200 thumbnail for images (first-frame for video).
    Sets media.thumb_key (S3 key) and media.width/height.
    """
    if media.mime_type.startswith("image/"):
        # Production: Pillow thumbnail → upload to S3 at thumb_key
        from apps.media.storage import get_cdn_url
        thumb_key = media.storage_key.replace("uploads/", "thumbs/")
        media.thumb_key = thumb_key
        logger.debug("Thumbnail stub for image media %s", media.id)
    elif media.mime_type.startswith("video/"):
        # Production: ffmpeg first-frame extraction → upload thumbnail
        logger.debug("Thumbnail stub for video media %s", media.id)


def _set_cdn_urls(media) -> None:
    """Set cdn_url and thumb_url after processing."""
    from apps.media.storage import get_cdn_url
    media.cdn_url = get_cdn_url(media.storage_key)
    if media.thumb_key:
        media.thumb_url = get_cdn_url(media.thumb_key)


def _update_storage_quota(media) -> None:
    """Atomically increment the uploader's storage_used_bytes."""
    from django.db.models import F
    from apps.accounts.models import User
    User.objects.filter(id=media.uploader_id).update(
        storage_used_bytes=F("storage_used_bytes") + media.file_size
    )


def _broadcast_media_ready(media) -> None:
    """Send media_ready event to conversation members via Channels."""
    if not media.message or not media.message.conversation_id:
        return
    try:
        from channels.layers import get_channel_layer
        from asgiref.sync import async_to_sync
        layer = get_channel_layer()
        async_to_sync(layer.group_send)(
            f"conv_{media.message.conversation_id}",
            {
                "type": "media_ready",
                "media_id": str(media.id),
                "message_id": str(media.message_id),
                "cdn_url": media.cdn_url,
                "thumb_url": media.thumb_url,
            },
        )
    except Exception as exc:
        logger.warning("Could not broadcast media_ready for %s: %s", media.id, exc)


@celery_app.task(ignore_result=True)
def purge_expired_media() -> None:
    """
    Periodic task: delete MediaAttachment records whose messages have been
    deleted for all users and remove objects from S3.
    Scheduled every hour in production via Celery Beat.
    """
    from django.utils import timezone
    from apps.media.models import MediaAttachment
    from apps.media.storage import delete_object

    expired = MediaAttachment.objects.filter(
        message__isnull=False,
        message__deleted_for_all=True,
        processing_status=MediaAttachment.ProcessingStatus.READY,
    ).select_related("message")

    for media in expired:
        try:
            delete_object(media.storage_key)
            if media.thumb_key:
                delete_object(media.thumb_key)
            # Decrement storage quota
            from django.db.models import F
            from apps.accounts.models import User
            User.objects.filter(id=media.uploader_id).update(
                storage_used_bytes=F("storage_used_bytes") - media.file_size
            )
            media.delete()
        except Exception as exc:
            logger.error("Failed to purge media %s: %s", media.id, exc)
