"""
Audit log model (SRS §4.2.18).

audit_auditlog — Immutable security event log.

Note: The SRS calls for monthly partitioning. Django doesn't natively manage
Postgres PARTITION BY RANGE tables, so partitions are created via a management
command (`create_audit_partitions`) rather than through migrations.
"""
from __future__ import annotations

from django.db import models


class AuditLog(models.Model):
    """
    Immutable audit trail entry (SRS §4.2.18 / SRS REQ-SEC-009).

    Never update or delete rows in this table from application code.
    Anonymisation (replace user_id with NULL on account deletion) is the
    only permitted mutation, performed by the GDPR purge task.
    """

    # BigAutoField for high-volume append-only table (avoids UUID overhead).
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.SET_NULL,  # REQ-USR-032: anonymise, don't delete
        null=True,
        blank=True,
        related_name="audit_logs",
        db_index=False,  # Index defined manually below for the partitioned table
    )
    event_type = models.CharField(max_length=100)
    resource_type = models.CharField(max_length=50, null=True, blank=True)
    resource_id = models.UUIDField(null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.TextField(null=True, blank=True)
    request_id = models.UUIDField(null=True, blank=True)
    metadata = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "audit_auditlog"
        managed = True  # Django manages the table; partitions are managed separately.
        indexes = [
            models.Index(fields=["user", "-created_at"], name="idx_audit_user"),
            models.Index(fields=["event_type", "-created_at"], name="idx_audit_event"),
        ]

    def __str__(self) -> str:
        return f"AuditLog({self.event_type!r} at {self.created_at})"
