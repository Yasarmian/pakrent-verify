import getpass

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role, User, UserProfile, UserRole


class Command(BaseCommand):
    help = "Break-glass: create a SYSTEM_ADMIN account (the role cannot be granted through the application)."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument("--mobile", default="")

    @transaction.atomic
    def handle(self, *args, **opts):
        if User.objects.filter(email=opts["email"].lower()).exists():
            raise CommandError("A user with this email already exists.")
        password = getpass.getpass("Password: ")
        if len(password) < 12 or password != getpass.getpass("Repeat password: "):
            raise CommandError("Passwords must match and be at least 12 characters.")
        user = User.objects.create_user(email=opts["email"], password=password, full_name=opts["name"],
                                        mobile_number=opts["mobile"], mfa_required=True,
                                        email_verified_at=timezone.now(), terms_accepted_at=timezone.now())
        UserProfile.objects.create(user=user)
        UserRole.objects.create(user=user, role=Role.objects.get(code="SYSTEM_ADMIN"), status="APPROVED",
                                decided_at=timezone.now(), decision_note="Created via create_system_admin")
        from apps.audit.services import record

        record("role.granted", target=user, metadata={"role": "SYSTEM_ADMIN", "via": "management_command"})
        self.stdout.write(self.style.SUCCESS("System administrator created. MFA is required at sign-in."))
