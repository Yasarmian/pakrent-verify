from django.db import migrations

from apps.core.migration_utils import postgres_only_sql

FORWARD = """
CREATE OR REPLACE FUNCTION pakrent_version_immutable() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.locked_at IS NOT NULL THEN
      RAISE EXCEPTION 'locked agreement versions cannot be deleted';
    END IF;
    RETURN OLD;
  END IF;
  IF OLD.locked_at IS NOT NULL AND (
       NEW.content IS DISTINCT FROM OLD.content OR NEW.content_hash IS DISTINCT FROM OLD.content_hash OR
       NEW.version_number IS DISTINCT FROM OLD.version_number OR NEW.agreement_id IS DISTINCT FROM OLD.agreement_id OR
       NEW.locked_at IS DISTINCT FROM OLD.locked_at) THEN
    RAISE EXCEPTION 'locked agreement version content is immutable';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS agreements_version_immutable ON agreements_agreementversion;
CREATE TRIGGER agreements_version_immutable BEFORE UPDATE OR DELETE ON agreements_agreementversion
  FOR EACH ROW EXECUTE FUNCTION pakrent_version_immutable();

CREATE OR REPLACE FUNCTION pakrent_terms_immutable() RETURNS trigger AS $$
DECLARE locked timestamptz;
BEGIN
  SELECT locked_at INTO locked FROM agreements_agreementversion WHERE id = OLD.version_id;
  IF locked IS NOT NULL THEN
    RAISE EXCEPTION 'terms of a locked agreement version are immutable';
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS agreements_terms_immutable ON agreements_agreementterms;
CREATE TRIGGER agreements_terms_immutable BEFORE UPDATE OR DELETE ON agreements_agreementterms
  FOR EACH ROW EXECUTE FUNCTION pakrent_terms_immutable();
"""
REVERSE = """
DROP TRIGGER IF EXISTS agreements_version_immutable ON agreements_agreementversion;
DROP FUNCTION IF EXISTS pakrent_version_immutable();
DROP TRIGGER IF EXISTS agreements_terms_immutable ON agreements_agreementterms;
DROP FUNCTION IF EXISTS pakrent_terms_immutable();
"""


class Migration(migrations.Migration):
    dependencies = [("agreements", "0001_initial")]
    operations = [postgres_only_sql(FORWARD, REVERSE)]
