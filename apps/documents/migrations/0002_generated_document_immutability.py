from django.db import migrations

from apps.core.migration_utils import postgres_only_sql

FORWARD = """
CREATE OR REPLACE FUNCTION pakrent_generated_doc_immutable() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'finalised generated documents cannot be deleted';
  END IF;
  IF NEW.file IS DISTINCT FROM OLD.file OR NEW.sha256 IS DISTINCT FROM OLD.sha256 OR
     NEW.version_id IS DISTINCT FROM OLD.version_id OR NEW.is_demonstration IS DISTINCT FROM OLD.is_demonstration THEN
    RAISE EXCEPTION 'finalised generated documents are immutable';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS documents_generated_immutable ON documents_generateddocument;
CREATE TRIGGER documents_generated_immutable BEFORE UPDATE OR DELETE ON documents_generateddocument
  FOR EACH ROW EXECUTE FUNCTION pakrent_generated_doc_immutable();
"""
REVERSE = """
DROP TRIGGER IF EXISTS documents_generated_immutable ON documents_generateddocument;
DROP FUNCTION IF EXISTS pakrent_generated_doc_immutable();
"""


class Migration(migrations.Migration):
    dependencies = [("documents", "0001_initial")]
    operations = [postgres_only_sql(FORWARD, REVERSE)]
