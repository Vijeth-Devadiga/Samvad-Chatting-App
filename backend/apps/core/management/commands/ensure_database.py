"""
Management command: ensure_database

Creates the PostgreSQL database(s) configured in settings.DATABASES if they
don't already exist yet, using the same DB_* credentials from .env that the
app itself connects with (config/settings/base.py). Intended to run once at
backend startup, before `migrate`:

    python manage.py ensure_database
    python manage.py migrate

Safe by design:
  - Never reads or logs the password; it's passed straight to psycopg and
    never interpolated into a query string.
  - The target database name is passed as a bind parameter when checking
    for existence, and quoted as a SQL identifier (psycopg.sql.Identifier)
    when creating it — no string-formatted SQL, so a malicious/odd DB name
    in the environment can't be used for SQL injection.
  - Connects only to the standard "postgres" maintenance database to run
    the existence check / CREATE DATABASE; never touches app data.
  - Idempotent — if the database already exists, it does nothing and exits
    cleanly, so it's safe to run on every startup/deploy.
  - Fails loudly (CommandError) rather than silently continuing if it can't
    reach Postgres or lacks permission to create the database — a broken
    DB should stop startup, not be swallowed.
"""
from __future__ import annotations

import psycopg
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from psycopg import sql

# Database Django never needs us to create — it's the server's own
# always-present maintenance database, used only as a connection target.
MAINTENANCE_DB = "postgres"


class Command(BaseCommand):
    help = "Create the configured PostgreSQL database(s) if they don't already exist."

    def add_arguments(self, parser):
        parser.add_argument(
            "--database",
            action="append",
            dest="aliases",
            default=None,
            help=(
                "Django DATABASES alias to ensure (e.g. default, replica). "
                "May be passed multiple times. Defaults to all configured aliases."
            ),
        )

    def handle(self, *args, **options):
        aliases = options["aliases"] or list(settings.DATABASES.keys())

        for alias in aliases:
            if alias not in settings.DATABASES:
                raise CommandError(f"Unknown database alias '{alias}' (not in settings.DATABASES).")
            self._ensure_database(alias, settings.DATABASES[alias])

    def _ensure_database(self, alias: str, db_config: dict) -> None:
        if db_config.get("ENGINE") != "django.db.backends.postgresql":
            self.stdout.write(f"[{alias}] not a PostgreSQL database — skipping.")
            return

        db_name = db_config["NAME"]
        user = db_config["USER"]
        password = db_config["PASSWORD"]
        host = db_config["HOST"] or "localhost"
        port = db_config["PORT"] or "5432"

        if not db_name or not user:
            raise CommandError(
                f"[{alias}] DB_NAME/DB_USER are not set — check your .env file "
                f"(see .env.example)."
            )

        try:
            # Connect to the maintenance DB, not the target DB (which may not
            # exist yet). autocommit=True is required — CREATE DATABASE
            # cannot run inside a transaction block.
            conn = psycopg.connect(
                dbname=MAINTENANCE_DB,
                user=user,
                password=password,
                host=host,
                port=port,
                connect_timeout=5,
                autocommit=True,
            )
        except psycopg.OperationalError as exc:
            raise CommandError(
                f"[{alias}] Could not connect to PostgreSQL at {host}:{port} as "
                f"user '{user}' to check/create database '{db_name}'. Verify "
                f"DB_HOST/DB_PORT/DB_USER/DB_PASSWORD in .env and that Postgres "
                f"is running. Original error: {exc}"
            ) from exc

        try:
            with conn.cursor() as cur:
                # Bind parameter — never string-formatted into the query.
                cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
                exists = cur.fetchone() is not None

                if exists:
                    self.stdout.write(f"[{alias}] database '{db_name}' already exists — skipping.")
                    return

                # sql.Identifier safely quotes the name; CREATE DATABASE does
                # not support bind parameters, so this is the correct way to
                # inject a dynamic identifier without risking SQL injection.
                cur.execute(
                    sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name))
                )
                self.stdout.write(self.style.SUCCESS(f"[{alias}] created database '{db_name}'."))
        except psycopg.errors.InsufficientPrivilege as exc:
            raise CommandError(
                f"[{alias}] user '{user}' lacks CREATEDB privilege in PostgreSQL — "
                f"grant it with: ALTER USER {user} CREATEDB; (or create the "
                f"database manually)."
            ) from exc
        finally:
            conn.close()
