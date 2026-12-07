import os
import stat

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core.demo_data import seed_demo_accounts, seed_reference_data


class Command(BaseCommand):
    help = ("Create fictional demonstration accounts with newly generated random passwords. Refuses to run "
            "unless DEMO_MODE is on. Credentials are printed once and optionally written to a 0600 file.")

    def add_arguments(self, parser):
        parser.add_argument("--output", help="Write credentials to this file (permissions 0600)")
        parser.add_argument("--keep-passwords", action="store_true", help="Do not rotate existing demo passwords")

    def handle(self, *args, **opts):
        if not settings.DEMO_MODE:
            raise CommandError("DEMO_MODE is off; demonstration accounts are not allowed.")
        seed_reference_data()
        creds, _users = seed_demo_accounts(reset_passwords=not opts["keep_passwords"])
        lines = ["PakRent Verify demonstration accounts (fictional). Privileged accounts need an OTP at sign-in;",
                 "in DEMO_MODE the code is displayed on screen for demo accounts only.", ""]
        lines += [f"{key:18} {email:38} {password}" for key, (email, password) in creds.items()]
        text = "\n".join(lines) + "\n"
        if opts.get("output"):
            fd = os.open(opts["output"], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, stat.S_IRUSR | stat.S_IWUSR)
            with os.fdopen(fd, "w") as fh:
                fh.write(text)
            self.stdout.write(self.style.SUCCESS(f"Credentials written to {opts['output']}"))
        self.stdout.write(text)
