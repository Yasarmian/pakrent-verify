# 30. Maintenance guide

## Routine tasks

| Frequency | Task |
|---|---|
| Daily (automatic) | `run_scheduled_jobs`: activate due agreements, expire ended ones, reminders, registration-deadline reminders, signed audit checkpoint |
| Daily | Check the cron log and `/admin-panel/security/` |
| Weekly | Verify audit chain; review pending role requests and stale applications |
| Monthly | Restore test from backup; review officer assignments; `pip list --outdated` and security advisories |
| Quarterly | Rotate SMTP/storage credentials; review policies and templates with legal advisers |
| Yearly | Penetration test; review data-retention; Django LTS upgrade planning (5.2 support ends April 2028) |

## Dependency updates
```bash
pip install -r requirements-dev.txt --upgrade-strategy only-if-needed
pip-audit -r requirements.txt          # optional tool
pytest && python manage.py check --deploy --settings=config.settings.production
```
Pin versions in `requirements.txt`, commit, and let CI run before deploying.

## Key rotation

| Key | Effect of change | Procedure |
|---|---|---|
| `DJANGO_SECRET_KEY` | Logs everyone out, invalidates e-mail/reset links | Change and redeploy |
| `JWT_SIGNING_KEY` | All API tokens invalid | Change; mobile users log in again |
| `HASH_PEPPER` | OTP challenges, lookup hashes and verification-token hashes stop matching | **Do not rotate** without a re-hash migration |
| `FIELD_ENCRYPTION_KEY` | Encrypted CNICs unreadable | Re-encrypt with a migration that reads with the old key and writes with the new one |
| `AUDIT_CHECKPOINT_KEY` | Old checkpoints fail verification | Record the old key securely; new checkpoints use the new key |

## Adding a district or province
1. Provincial admin (or system admin) adds the district/tehsils (Django admin or a data migration).
2. District admin adds police stations and area mappings.
3. Provincial admin creates the district policy and, if the law differs, a province-specific template.
4. Assign legal and police officers.
No code change is needed. For another province, record its tenancy law in the legal matrix and adjust policy fields.

## Translations
```bash
python manage.py makemessages -l ur --ignore=.venv
python scripts/fill_urdu_po.py          # fills known strings from scripts/ur_translations.py
python manage.py compilemessages -l ur
```
Have a native speaker review new Urdu strings; 356 of 1,085 strings are translated at this version (the rest fall back to English).

## Regenerating documentation artefacts
```bash
python scripts/generate_schema_docs.py              # docs/06_database_schema.md
python manage.py spectacular --file docs/api/openapi.json --format openapi-json
python scripts/generate_postman.py                  # Postman collection
```

## Data retention
Stored documents have `retention_until`; deleted uploads are soft-deleted (`deleted_at`). Define retention periods
with the legal adviser before production and add a purge job; the audit log is never purged by the application.
