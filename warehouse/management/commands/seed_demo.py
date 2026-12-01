"""
Idempotent demo setup.

- Creates/updates the three demo accounts from EVAL_* environment variables.
- Ensures the 5x5 grid and shuttle SH-01 exist.
- Seeds reproducible pallet history (fixed RNG seed, dates relative to today) ONLY when the
  database has no pallets yet, so re-running never duplicates or destroys existing stock.
"""

import os
import random
from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from warehouse.models import Location, Pallet, Shuttle, StockMovement, User
from warehouse.services import ensure_locations

DEMO_ACCOUNTS = [
    ("EVAL_ADMIN_USERNAME", "EVAL_ADMIN_PASSWORD", User.Role.ADMIN, "demo_admin"),
    ("EVAL_AUDITOR_USERNAME", "EVAL_AUDITOR_PASSWORD", User.Role.AUDITOR, "demo_auditor"),
    ("EVAL_TECHNICIAN_USERNAME", "EVAL_TECHNICIAN_PASSWORD", User.Role.TECHNICIAN, "demo_technician"),
]

ITEMS = [
    "Bottled Water 1L",
    "Cardboard Boxes (flat)",
    "Rice 25kg Sacks",
    "LED Bulbs 9W",
    "Printer Paper A4",
    "Cooking Oil 5L",
    "Hand Sanitiser 500ml",
    "Copper Wire 2.5mm",
    "Ceramic Tiles 60x60",
    "Detergent Powder 1kg",
    "Notebook Packs",
    "Steel Bolts M10",
]

HISTORY_SEED = 42
HISTORY_DAYS = 10
TARGET_START_OCCUPANCY = 6


class Command(BaseCommand):
    help = "Create/update demo accounts and seed warehouse + history data (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--skip-users", action="store_true", help="Do not touch demo accounts (no EVAL_* needed)."
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if not options["skip_users"]:
            self._seed_users()
        ensure_locations()
        shuttle, created = Shuttle.objects.get_or_create(
            identifier="SH-01", defaults={"status": Shuttle.Status.IDLE, "battery_percent": 87}
        )
        self.stdout.write(f"Shuttle {shuttle.identifier}: {'created' if created else 'exists'}")

        if Pallet.objects.exists():
            self.stdout.write("Pallets already present: history seed skipped (no changes to stock).")
        else:
            self._seed_history()
        in_stock = Pallet.objects.filter(status=Pallet.Status.IN_STOCK).count()
        self.stdout.write(self.style.SUCCESS(f"Seed complete. In-stock pallets: {in_stock}/24"))

    def _seed_users(self):
        missing = [n for u, p, _, _ in DEMO_ACCOUNTS for n in (u, p) if not os.environ.get(n)]
        if missing:
            raise CommandError(
                "Missing environment variables: " + ", ".join(missing)
                + ". Set them (see .env.example) or pass --skip-users."
            )
        for user_var, pass_var, role, _default in DEMO_ACCOUNTS:
            username = os.environ[user_var].strip()
            user, created = User.objects.get_or_create(username=username)
            user.role = role
            user.is_active = True
            user.is_staff = role == User.Role.ADMIN
            user.set_password(os.environ[pass_var])
            user.save()
            self.stdout.write(f"Demo user {username} ({role}): {'created' if created else 'updated'}")

    def _seed_history(self):
        """Simulate loads/unloads over the previous HISTORY_DAYS days with a fixed RNG seed."""
        rng = random.Random(HISTORY_SEED)
        tz = timezone.get_current_timezone()
        today = timezone.localdate()
        tech = User.objects.filter(role=User.Role.TECHNICIAN).first()
        storage = list(Location.objects.filter(is_transfer_point=False).order_by("row", "column"))
        occupied: dict[int, Pallet] = {}
        counter = 1000

        def at(day, minutes):
            return timezone.make_aware(
                datetime.combine(day, time(8, 0)) + timedelta(minutes=minutes), tz
            )

        def load(when):
            nonlocal counter
            free = [loc for loc in storage if loc.id not in occupied]
            if not free:
                return
            loc = rng.choice(free)
            counter += 1
            p = Pallet.objects.create(
                pallet_number=f"P-{counter}",
                barcode=f"BC{counter:06d}{rng.randint(10, 99)}",
                item_name=rng.choice(ITEMS),
                quantity=rng.randint(10, 400),
                location=loc,
                loaded_at=when,
                loaded_by=tech,
            )
            StockMovement.objects.create(
                type="LOAD", pallet=p, location=loc, performed_by=tech, created_at=when
            )
            occupied[loc.id] = p

        def unload(when):
            if not occupied:
                return
            loc_id = rng.choice(sorted(occupied))
            p = occupied.pop(loc_id)
            p.status = Pallet.Status.UNLOADED
            p.unloaded_at = when
            p.unloaded_by = tech
            p.save()
            StockMovement.objects.create(
                type="UNLOAD", pallet=p, location_id=loc_id, performed_by=tech, created_at=when
            )

        first_day = today - timedelta(days=HISTORY_DAYS)
        for i in range(TARGET_START_OCCUPANCY):
            load(at(first_day, i * 15))
        # Previous days only (never today), so all seeded events are in the past.
        for d in range(HISTORY_DAYS - 1, 0, -1):
            day = today - timedelta(days=d)
            events = ["load"] * rng.randint(1, 4) + ["unload"] * rng.randint(1, 4)
            rng.shuffle(events)
            for j, ev in enumerate(events):
                when = at(day, 30 + j * 45 + rng.randint(0, 20))
                load(when) if ev == "load" else unload(when)
        self.stdout.write(
            f"Seeded {Pallet.objects.count()} pallets of history over {HISTORY_DAYS} days "
            f"(seed={HISTORY_SEED})."
        )
