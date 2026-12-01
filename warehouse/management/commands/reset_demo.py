"""
DESTRUCTIVE: wipe warehouse stock/history and re-seed. Kept separate from seed_demo on purpose.

Safety limits: only runs against SQLite, only when SQLITE_PATH is explicitly set, and only with --yes.
User accounts are never deleted (demo accounts are reset by seed_demo).
"""

import os

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from warehouse.models import Pallet, StockMovement


class Command(BaseCommand):
    help = "Delete all pallets and movements in the SQLite evaluation DB at SQLITE_PATH, then re-seed."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Confirm the destructive reset.")

    def handle(self, *args, **options):
        db = settings.DATABASES["default"]
        if "sqlite" not in db["ENGINE"]:
            raise CommandError("reset_demo only runs against a SQLite evaluation database.")
        if not os.environ.get("SQLITE_PATH"):
            raise CommandError("Set SQLITE_PATH explicitly to the evaluation database to reset.")
        if not options["yes"]:
            raise CommandError(f"This deletes all stock history in {db['NAME']}. Re-run with --yes.")
        with transaction.atomic():
            StockMovement.objects.all().delete()
            Pallet.objects.all().delete()
        self.stdout.write(self.style.WARNING(f"Cleared stock in {db['NAME']}."))
        call_command("seed_demo")
