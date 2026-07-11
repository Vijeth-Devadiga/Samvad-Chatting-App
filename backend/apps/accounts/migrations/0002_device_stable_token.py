"""
Migration: add stable_token to Device (FIX MED-8).

Adds the stable identity token field. Existing rows get a random UUID as a
one-off default so the migration is non-destructive.
"""
import uuid
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        # Step 1: add nullable column so existing rows are unaffected.
        migrations.AddField(
            model_name="device",
            name="stable_token",
            field=models.UUIDField(null=True, blank=True),
        ),
        # Step 2: backfill existing rows with random UUIDs via RunSQL.
        migrations.RunSQL(
            sql='UPDATE accounts_device SET stable_token = gen_random_uuid() WHERE stable_token IS NULL',
            reverse_sql=migrations.RunSQL.noop,
        ),
        # Step 3: make non-nullable now that every row has a value.
        migrations.AlterField(
            model_name="device",
            name="stable_token",
            field=models.UUIDField(db_index=True),
        ),
        # Step 4: drop old unique_together on (user, device_name), add new one.
        migrations.AlterUniqueTogether(
            name="device",
            unique_together={("user", "stable_token")},
        ),
    ]
