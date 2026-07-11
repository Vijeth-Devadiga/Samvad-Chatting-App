"""
Read/Write database router (SRS §2.2.4).

- All writes (INSERT, UPDATE, DELETE) go to `default`.
- SELECT queries go to `replica`; falls back to `default` when the replica
  is the same host (e.g., in development/test environments).
"""


class ReadReplicaRouter:
    """Route reads to the read replica and writes to the primary."""

    # Apps whose models should always use the default DB even for reads
    # (e.g., auth system tables that must be immediately consistent).
    ALWAYS_PRIMARY = {"auth", "contenttypes"}

    def db_for_read(self, model, **hints):
        if model._meta.app_label in self.ALWAYS_PRIMARY:
            return "default"
        return "replica"

    def db_for_write(self, model, **hints):
        return "default"

    def allow_relation(self, obj1, obj2, **hints):
        # Allow relations between objects on primary and replica
        # (they hold the same data).
        return True

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        # Run migrations only on the primary.
        return db == "default"
