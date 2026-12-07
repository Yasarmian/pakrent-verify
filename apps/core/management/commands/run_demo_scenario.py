from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core import scenario


class Command(BaseCommand):
    help = "Run the complete fictional end-to-end demonstration scenario (DEMO_MODE only)."

    def handle(self, *args, **opts):
        if not settings.DEMO_MODE:
            raise CommandError("DEMO_MODE is off.")
        result = scenario.run(log=lambda m: self.stdout.write(" - " + m))
        self.stdout.write(self.style.SUCCESS(f"Scenario complete. Active agreement: {result['main'].reference}"))
