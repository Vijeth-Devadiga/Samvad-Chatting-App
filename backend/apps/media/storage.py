"""
Storage backend abstraction (SRS §10).

Supports two backends:
  - S3 (production): AWS S3 or MinIO-compatible presigned URLs
  - Local (development/test): filesystem storage under LOCAL_MEDIA_ROOT
"""
from __future__ import annotations
import logging
import uuid
from pathlib import Path
from django.conf import settings

logger = logging.getLogger("samvad.media.storage")


def generate_presigned_upload_url(object_key: str, mime_type: str, file_size: int) -> dict:
    """
    Generate a presigned PUT URL so the client can upload directly to S3.
    Returns {"url": ..., "fields": ..., "key": ...}
    """
    if settings.MEDIA_STORAGE_BACKEND == "local":
        return _local_upload_stub(object_key, mime_type)
    return _s3_presigned_url(object_key, mime_type, file_size)


def _s3_presigned_url(key: str, mime_type: str, file_size: int) -> dict:
    import boto3
    from botocore.config import Config

    s3 = boto3.client(
        "s3",
        region_name=settings.AWS_S3_REGION_NAME,
        endpoint_url=settings.AWS_S3_ENDPOINT_URL,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        config=Config(signature_version="s3v4"),
    )

    conditions = [
        ["content-length-range", 1, settings.MAX_MEDIA_UPLOAD_BYTES],
        ["eq", "$Content-Type", mime_type],
    ]

    response = s3.generate_presigned_post(
        Bucket=settings.AWS_STORAGE_BUCKET_NAME,
        Key=key,
        Fields={"Content-Type": mime_type},
        Conditions=conditions,
        ExpiresIn=settings.MEDIA_UPLOAD_URL_TTL_SECONDS,
    )

    return {
        "upload_url": response["url"],
        "upload_fields": response["fields"],
        "object_key": key,
        "expires_in_seconds": settings.MEDIA_UPLOAD_URL_TTL_SECONDS,
    }


def _local_upload_stub(key: str, mime_type: str) -> dict:
    """
    Development stub — client should POST file to /api/v1/media/<key>/upload-local.
    The real local upload handler writes the file to LOCAL_MEDIA_ROOT/<key>.
    """
    return {
        "upload_url": f"/api/v1/media/local-upload/{key}",
        "upload_fields": {},
        "object_key": key,
        "expires_in_seconds": settings.MEDIA_UPLOAD_URL_TTL_SECONDS,
        "backend": "local",
    }


def get_cdn_url(object_key: str) -> str:
    """Return the public CDN URL for a processed media object."""
    if settings.CDN_BASE_URL:
        return f"{settings.CDN_BASE_URL.rstrip('/')}/{object_key}"
    if settings.MEDIA_STORAGE_BACKEND == "local":
        return f"/media-local/{object_key}"
    return f"https://{settings.AWS_STORAGE_BUCKET_NAME}.s3.{settings.AWS_S3_REGION_NAME}.amazonaws.com/{object_key}"


def delete_object(object_key: str) -> None:
    """Delete an object from the storage backend."""
    if settings.MEDIA_STORAGE_BACKEND == "local":
        path = Path(settings.LOCAL_MEDIA_ROOT) / object_key
        path.unlink(missing_ok=True)
        return
    try:
        import boto3
        s3 = boto3.client("s3", region_name=settings.AWS_S3_REGION_NAME,
                          endpoint_url=settings.AWS_S3_ENDPOINT_URL,
                          aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
                          aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY)
        s3.delete_object(Bucket=settings.AWS_STORAGE_BUCKET_NAME, Key=object_key)
    except Exception as exc:
        logger.error("Failed to delete object %s: %s", object_key, exc)
