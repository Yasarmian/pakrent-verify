"""Generate docs/06_database_schema.md (Mermaid ERD + data dictionary) from the Django models, so the database
documentation never drifts from the code. Run: python manage.py shell < scripts/generate_schema_docs.py
or: DJANGO_SETTINGS_MODULE=config.settings.development python scripts/generate_schema_docs.py"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
import django  # noqa: E402

django.setup()
from django.apps import apps  # noqa: E402
from django.db import connection, models  # noqa: E402

OURS = [a for a in apps.get_app_configs() if a.name.startswith("apps.")]
out = ["# Database schema, ERD and data dictionary", "",
       "_Generated from the Django models by `scripts/generate_schema_docs.py`. Do not edit by hand._", "",
       "Database: PostgreSQL 16. Primary keys are UUIDs except append-only logs (big integers). Monetary values are "
       "`numeric(12,2)` in PKR. Identity numbers are stored encrypted (Fernet) plus a keyed HMAC for uniqueness.", ""]

# ---- ERD (relationships only, to stay readable)
out += ["## Entity relationship diagram", "", "```mermaid", "erDiagram"]
seen = set()
for app in OURS:
    for m in app.get_models():
        for f in m._meta.get_fields():
            if isinstance(f, (models.ForeignKey, models.OneToOneField)) and f.concrete:
                target = f.related_model
                if not target or target._meta.app_label not in [a.label for a in OURS]:
                    continue
                a, b = m.__name__, target.__name__
                card = "|o--||" if isinstance(f, models.OneToOneField) else "}o--||"
                key = (a, b, f.name)
                if key in seen:
                    continue
                seen.add(key)
                out.append(f'    {a} {card} {b} : "{f.name}"')
out += ["```", ""]

# ---- data dictionary
out += ["## Data dictionary", ""]
for app in OURS:
    app_models = list(app.get_models())
    if not app_models:
        continue
    out += [f"### {app.verbose_name} (`{app.label}`)", ""]
    for m in app_models:
        doc = (m.__doc__ or "").strip().split("\n")[0]
        if doc.startswith(m.__name__ + "("):
            doc = ""
        out += [f"#### {m.__name__} — table `{m._meta.db_table}`", ""]
        if doc:
            out += [doc, ""]
        out += ["| Column | Type | Null | Notes |", "|---|---|---|---|"]
        for f in m._meta.concrete_fields:
            col = f.column
            typ = f.db_type(connection) or f.get_internal_type()
            notes = []
            if f.primary_key:
                notes.append("PK")
            if f.unique and not f.primary_key:
                notes.append("unique")
            if f.is_relation:
                notes.append(f"FK → {f.related_model._meta.db_table}")
            if getattr(f, "choices", None):
                vals = [str(c[0]) for c in f.choices][:8]
                notes.append("one of: " + ", ".join(vals) + (" …" if len(f.choices) > 8 else ""))
            if f.help_text:
                notes.append(str(f.help_text))
            out.append(f"| `{col}` | {typ} | {'yes' if f.null else 'no'} | {'; '.join(notes)} |")
        cons = [c.name for c in m._meta.constraints]
        idx = [i.name or ",".join(i.fields) for i in m._meta.indexes]
        if cons:
            out.append("")
            out.append("Constraints: " + ", ".join(f"`{c}`" for c in cons))
        if idx:
            out.append("")
            out.append("Indexes: " + ", ".join(f"`{i}`" for i in idx))
        out.append("")

out += ["## Database-level protections (migrations)", "",
        "| Object | Purpose |", "|---|---|",
        "| `audit_auditlog` trigger | Rejects UPDATE and DELETE (append-only audit log) |",
        "| `agreements_agreementversion` trigger | Rejects content/hash changes once a version is locked |",
        "| `agreements_agreementterms` trigger | Rejects changes to terms of a locked version |",
        "| `documents_generateddocument` trigger | Rejects changes to file, hash or version of a generated PDF |",
        "| `one_active_exclusive_tenancy_per_unit` | Partial unique index: one occupying exclusive tenancy per unit |",
        "| `simulated_registration_never_official` | A simulated registration can never be stored as official |", ""]
target = ROOT / "docs" / "06_database_schema.md"
target.write_text("\n".join(out), encoding="utf-8")
print(f"wrote {target} ({len(out)} lines)")
