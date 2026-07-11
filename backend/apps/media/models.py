"""
Media models (SRS §4.2.15).

media_mediaattachment — Uploaded file metadata, processing state, and CDN URLs.
"""
from __future__ import annotations

import uuid

from django.db import models


class MediaAttachment(models.Model):
    """
    An uploaded media file, attached to a message (SRS §4.2.15).

    The lifecycle is:
      1. Client POSTs to /media/upload-url → gets presigned S3 PUT URL.
      2. Client uploads directly to S3.
      3. Client POSTs to /media/{id}/confirm.
      4. Celery `process_media` task runs: virus scan → EXIF strip → thumbnail
         generation → (video transcode) → sets CDN URLs → processing_status=ready.
      5. WS event `media_ready` is broadcast to the conversation.
    """

    class ProcessingStatus(models.TextChoices):
        PENDING = "pending", "Pending upload"
        PROCESSING = "processing", "Processing"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"

    class VirusScanStatus(models.TextChoices):
        PENDING = "pending", "Not scanned"
        CLEAN = "clean", "Clean"
        INFECTED = "infected", "Infected"
        ERROR = "error", "Scan error"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    message = models.ForeignKey(
        "messaging.Message",
        on_delete=models.CASCADE,
        related_name="media_attachments",
        null=True,
        blank=True,
    )
    uploader = models.ForeignKey(
        "accounts.User", on_delete=models.RESTRICT, related_name="uploaded_media"
    )
    file_name = models.CharField(max_length=255)
    file_size = models.BigIntegerField()
    mime_type = models.CharField(max_length=100)

    # S3 object keys (private; not exposed to clients directly)
    storage_key = models.TextField()        # original upload key
    thumb_key = models.TextField(null=True, blank=True)

    # Public CDN URLs (set after processing completes)
    cdn_url = models.TextField(null=True, blank=True)
    thumb_url = models.TextField(null=True, blank=True)

    # Dimensions (images / video)
    width = models.IntegerField(null=True, blank=True)
    height = models.IntegerField(null=True, blank=True)
    duration_ms = models.IntegerField(null=True, blank=True)

    processing_status = models.CharField(
        max_length=20,
        choices=ProcessingStatus.choices,
        default=ProcessingStatus.PENDING,
    )
    virus_scan_status = models.CharField(
        max_length=20,
        choices=VirusScanStatus.choices,
        default=VirusScanStatus.PENDING,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    metadata = models.JSONField(null=True, blank=True)  # EXIF-stripped codec info

    class Meta:
        db_table = "media_mediaattachment"
        indexes = [
            models.Index(fields=["message"], name="idx_media_message"),
            models.Index(fields=["uploader"], name="idx_media_uploader"),
            models.Index(
                fields=["processing_status"],
                name="idx_media_processing",
                condition=~models.Q(processing_status="ready"),
            ),
        ]

    def __str__(self) -> str:
        return f"Media({self.file_name!r}, status={self.processing_status})"
