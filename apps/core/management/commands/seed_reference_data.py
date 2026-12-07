from django.core.management.base import BaseCommand

from apps.core.demo_data import seed_reference_data


class Command(BaseCommand):
    help = "Create/update provinces, Abbottabad demonstration jurisdictions, KP policy and agreement templates."

    def handle(self, *args, **opts):
        seed_reference_data()
        self.stdout.write(self.style.SUCCESS("Reference data is up to date."))
