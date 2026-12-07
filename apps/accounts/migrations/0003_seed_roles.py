from django.db import migrations

ROLES = [
    ("LANDLORD", "Landlord", False, False),
    ("TENANT", "Tenant", False, False),
    ("PROPERTY_DEALER", "Property dealer / rental agent", False, True),
    ("LEGAL_OFFICER", "Notary / legal verification officer", True, True),
    ("POLICE_OFFICER", "Police verification officer", True, True),
    ("DISTRICT_ADMIN", "District administrator", True, True),
    ("PROVINCIAL_ADMIN", "Provincial administrator", True, True),
    ("SYSTEM_ADMIN", "System administrator", True, True),
]


def seed(apps, schema_editor):
    Role = apps.get_model("accounts", "Role")
    for code, name, privileged, approval in ROLES:
        Role.objects.update_or_create(code=code, defaults={"name": name, "is_privileged": privileged,
                                                           "requires_approval": approval})


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
