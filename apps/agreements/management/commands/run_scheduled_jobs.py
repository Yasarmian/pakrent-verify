from datetime import date

from django.core.management.base import BaseCommand

from apps.agreements.jobs import run_all


class Command(BaseCommand):
    help = ("Daily jobs: activate agreements whose start date arrived, expire agreements past their end date, "
            "send expiry reminders (30/15/7/0 days) and police registration deadline reminders. Idempotent.")

    def add_arguments(self, parser):
        parser.add_argument("--date", help="Run as if today were YYYY-MM-DD (testing only).")

    def handle(self, *args, **opts):
        today = date.fromisoformat(opts["date"]) if opts.get("date") else None
        result = run_all(today)
        self.stdout.write(self.style.SUCCESS(" ".join(f"{k}={v}" for k, v in result.items())))
