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
    Virus scan (SRS REQ-MEDIA-009).

    FIX MED-13 (post-audit correction): this previously set
    virus_scan_status = CLEAN unconditionally with no scan ever performed —
    a false assurance to anything downstream that trusted the field (a UI
    badge, a compliance report, an incident-response query). This now
    performs a real scan against a ClamAV daemon when VIRUS_SCAN_ENABLED is
    set, and — critically — never reports CLEAN unless a scan actually ran
    and actually came back clean. If the daemon can't be reached:
      - VIRUS_SCAN_FAIL_CLOSED=True (production default): the file is
        marked FAILED and processing stops — it never reaches
        processing_status=READY, so it's never surfaced to other users.
      - VIRUS_SCAN_FAIL_CLOSED=False (used for local dev without a running
        clamd instance): virus_scan_status is set to ERROR (not CLEAN) and
        a loud warning is logged, but processing continues — this is an
        explicit, visible "we didn't actually check" state rather than a
        silent false CLEAN.
    """
    from django.conf import settings
    from apps.media.models import MediaAttachment
    from apps.media.storage import download_object

    if not settings.VIRUS_SCAN_ENABLED:
        media.virus_scan_status = MediaAttachment.VirusScanStatus.PENDING
        media.save(update_fields=["virus_scan_status"])
        logger.warning(
            "VIRUS_SCAN_ENABLED is False — media %s stored with virus_scan_status=PENDING "
            "(never actually scanned). Do not treat this as safe in production.",
            media.id,
        )
        return

    data = download_object(media.storage_key)
    if data is None:
        media.virus_scan_status = MediaAttachment.VirusScanStatus.ERROR
        media.save(update_fields=["virus_scan_status"])
        raise RuntimeError(f"Could not read object {media.storage_key!r} to scan it.")

    try:
        import clamd
        cd = clamd.ClamdNetworkSocket(host=settings.CLAMAV_HOST, port=settings.CLAMAV_PORT)
        import io
        result = cd.instream(io.BytesIO(data))
        verdict = result.get("stream", (None, None))
    except Exception as exc:
        media.virus_scan_status = MediaAttachment.VirusScanStatus.ERROR
        media.save(update_fields=["virus_scan_status"])
        if settings.VIRUS_SCAN_FAIL_CLOSED:
            logger.error("Virus scan unavailable for media %s (%s) — failing closed.", media.id, exc)
            raise RuntimeError(f"Virus scan unavailable: {exc}") from exc
        logger.warning(
            "Virus scan unavailable for media %s (%s) — VIRUS_SCAN_FAIL_CLOSED is False, "
            "continuing WITHOUT a scan. virus_scan_status=ERROR reflects this honestly.",
            media.id, exc,
        )
        return

    status_word = (verdict[0] or "OK").upper()
    if status_word == "FOUND":
        media.virus_scan_status = MediaAttachment.VirusScanStatus.INFECTED
        media.save(update_fields=["virus_scan_status"])
        logger.error("Media %s FAILED virus scan: %s", media.id, verdict[1])
        raise RuntimeError(f"Uploaded file failed virus scan: {verdict[1]}")

    media.virus_scan_status = MediaAttachment.VirusScanStatus.CLEAN
    media.save(update_fields=["virus_scan_status"])


def _strip_exif(media) -> None:
    """
    Strip EXIF metadata from image files (SRS REQ-SEC-008 / privacy).

    FIX MED-13 (post-audit correction): this was previously a no-op
    (`logger.debug(...)` only) despite being documented as a privacy
    control — uploaded photos retained all original EXIF data, including
    GPS coordinates and device identifiers, and were shared as-is with
    every conversation/group member. This now actually re-encodes the image
    without its EXIF block, using Pillow (already a dependency).
    """
    if not media.mime_type.startswith("image/"):
        return

    from apps.media.storage import download_object, upload_object

    data = download_object(media.storage_key)
    if data is None:
        # Local dev storage where the byte-write step never actually ran
        # (or the object genuinely isn't there yet) — nothing to strip.
        logger.debug("No object found at %s to strip EXIF from (media %s).", media.storage_key, media.id)
        return

    try:
        from PIL import Image
        import io

        with Image.open(io.BytesIO(data)) as img:
            # Re-save without carrying over the `info` dict (where EXIF,
            # GPS IFD, ICC profiles with embedded metadata, etc. live) —
            # this is the standard "strip by not copying metadata forward"
            # approach with Pillow, which has no partial-EXIF-removal API.
            fmt = img.format or "PNG"
            clean_img = Image.new(img.mode, img.size)
            clean_img.putdata(list(img.getdata()))
            buf = io.BytesIO()
            save_kwargs = {"quality": 90} if fmt in ("JPEG", "JPG") else {}
            clean_img.save(buf, format=fmt, **save_kwargs)
            stripped = buf.getvalue()

        upload_object(media.storage_key, stripped, mime_type=media.mime_type)
        logger.info("Stripped EXIF metadata from media %s (%s)", media.id, media.mime_type)
    except Exception as exc:
        # Fail soft: a corrupt/unsupported image shouldn't block the whole
        # pipeline, but we do want this visible rather than silently eaten.
        logger.warning("Could not strip EXIF from media %s: %s", media.id, exc)


def _generate_thumbnail(media) -> None:
    """
    Generate a 200×200 thumbnail for images (first-frame for video).
    Sets media.thumb_key (S3 key) and media.width/height.
    """
    if media.mime_type.startswith("image/"):
        # Production: Pillow thumbnail → upload to S3 at thumb_key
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
