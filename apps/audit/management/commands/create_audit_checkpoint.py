import json

from django.core.management.base import BaseCommand

from apps.audit.services import create_checkpoint


class Command(BaseCommand):
    help = "Create a signed audit checkpoint. Store the printed JSON outside the database (independent copy)."

    def handle(self, *args, **opts):
        cp = create_checkpoint()
        if cp is None:
            self.stdout.write("{}")
            return
        self.stdout.write(json.dumps({"id": cp.id, "last_entry_id": cp.last_entry_id,
                                      "last_entry_hash": cp.last_entry_hash, "entry_count": cp.entry_count,
                                      "signature": cp.signature, "created_at": cp.created_at.isoformat()}))
