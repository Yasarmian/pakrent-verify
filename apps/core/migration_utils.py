from django.db import migrations


def postgres_only_sql(forward, reverse):
    """RunSQL that is skipped on non-PostgreSQL databases (optional SQLite development)."""

    def _forward(apps, schema_editor):
        if schema_editor.connection.vendor == "postgresql":
            schema_editor.execute(forward)

    def _reverse(apps, schema_editor):
        if schema_editor.connection.vendor == "postgresql":
            schema_editor.execute(reverse)

    return migrations.RunPython(_forward, _reverse)
