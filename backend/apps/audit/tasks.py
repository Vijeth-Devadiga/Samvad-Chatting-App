"""Audit log write tasks."""
from config.celery import app as celery_app

@celery_app.task(ignore_result=True)
def write_audit_log(user_id, event_type, resource_type, resource_id, ip_address, user_agent, request_id, metadata):
    """Write an audit log entry asynchronously."""
    try:
        from apps.audit.models import AuditLog
        AuditLog.objects.create(
            user_id=user_id, event_type=event_type, resource_type=resource_type,
            resource_id=resource_id, ip_address=ip_address, user_agent=user_agent,
            request_id=request_id, metadata=metadata,
        )
    except Exception:
        import logging
        logging.getLogger("samvad.audit").exception("Failed to write audit log entry")
