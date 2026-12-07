"""Create synthetic properties and draft agreements for load testing (DEMO_MODE only, fictional data)."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core import scenario


class Command(BaseCommand):
    help = "Create N synthetic properties x M units with one draft agreement per unit (demo landlord)."

    def add_arguments(self, parser):
        parser.add_argument("--properties", type=int, default=10)
        parser.add_argument("--units", type=int, default=10)

    def handle(self, *args, **opts):
        if not settings.DEMO_MODE:
            raise CommandError("Load data can only be created in DEMO_MODE.")
        from apps.accounts.models import User
        from apps.agreements.services import create_agreement

        landlord = User.objects.get(email="landlord@demo.pakrent.invalid")
        legal = User.objects.get(email="legal@demo.pakrent.invalid")
        scenario.verify_identity(landlord)
        created = 0
        for p in range(opts["properties"]):
            prop = scenario.register_property(landlord, legal, title=f"Synthetic load block {p:03d}",
                                              units=[f"Unit {u:03d}" for u in range(opts["units"])])
            for unit in prop.units.all():
                create_agreement(landlord, unit=unit, terms=scenario.default_terms())
                created += 1
        self.stdout.write(self.style.SUCCESS(f"Created {opts['properties']} properties and {created} agreements."))
