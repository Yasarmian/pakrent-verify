import json

from django.core.management.base import BaseCommand, CommandError

from apps.audit.models import AuditCheckpoint
from apps.audit.services import verify_chain, verify_checkpoint


class Command(BaseCommand):
    help = "Verify the audit hash chain and all signed checkpoints."

    def handle(self, *args, **opts):
        ok, count, bad = verify_chain()
        cps = list(AuditCheckpoint.objects.all())
        cp_bad = [cp.id for cp in cps if not verify_checkpoint(cp)]
        self.stdout.write(json.dumps({"chain_ok": ok, "entries_checked": count, "first_bad_entry": bad,
                                      "checkpoints": len(cps), "bad_checkpoints": cp_bad}))
        if not ok or cp_bad:
            raise CommandError("Audit trail integrity check FAILED")
