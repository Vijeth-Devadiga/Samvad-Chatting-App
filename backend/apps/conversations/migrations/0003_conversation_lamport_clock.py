"""
Migration: add lamport_clock column to Conversation (FIX MED-3).

Default 0 means existing conversations will start their clock from their
actual message MAX(lamport_clock) — the service updates this atomically on
each new send so drift is impossible after migration day.
"""
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("conversations", "0002_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="conversation",
            name="lamport_clock",
            field=models.BigIntegerField(default=0),
        ),
        # Backfill existing conversations from their message history.
        migrations.RunSQL(
            sql="""
                UPDATE conversations_conversation c
                SET    lamport_clock = COALESCE(
                    (SELECT MAX(m.lamport_clock)
                     FROM   messages_message m
                     WHERE  m.conversation_id = c.id), 0)
            """,
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
