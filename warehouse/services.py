"""Warehouse business operations. Views stay thin; all state changes go through here."""

from datetime import datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from .exceptions import Conflict
from .models import (
    GRID_COLUMNS,
    GRID_ROWS,
    STORAGE_CAPACITY,
    TRANSFER_POINT,
    Location,
    Pallet,
    StockMovement,
)
from rest_framework.exceptions import ValidationError

HISTORY_DAYS = 7


def ensure_locations(location_model=Location):
    """Create the fixed 5x5 grid (idempotent)."""
    for row in GRID_ROWS:
        for col in GRID_COLUMNS:
            code = f"{col}{row}"
            location_model.objects.get_or_create(
                code=code,
                defaults={"column": col, "row": row, "is_transfer_point": code == TRANSFER_POINT},
            )


def _get_storage_location_for_update(code: str) -> Location:
    code = (code or "").strip().upper()
    try:
        loc = Location.objects.select_for_update().get(code=code)
    except Location.DoesNotExist:
        raise ValidationError({"location": [f"Unknown location '{code}'."]})
    if loc.is_transfer_point:
        raise ValidationError(
            {"location": ["A1 is the transfer point and cannot store a pallet."]}
        )
    return loc


def load_pallet(*, user, pallet_number, barcode, item_name, quantity, location) -> Pallet:
    """Palletise at A1 and transfer to `location`. Atomic; safe under concurrent requests."""
    with transaction.atomic():
        loc = _get_storage_location_for_update(location)
        current = Pallet.objects.filter(location=loc, status=Pallet.Status.IN_STOCK).first()
        if current:
            raise Conflict(
                f"Location {loc.code} is already occupied by pallet {current.pallet_number}.",
                code="location_occupied",
                field="location",
            )
        active = Pallet.objects.filter(status=Pallet.Status.IN_STOCK)
        dup = active.filter(pallet_number=pallet_number).first()
        if dup:
            raise Conflict(
                f"Pallet {pallet_number} is already in stock at {dup.location_id and dup.location.code}.",
                code="duplicate_pallet_number",
                field="pallet_number",
            )
        dup = active.filter(barcode=barcode).first()
        if dup:
            raise Conflict(
                f"Barcode {barcode} is already in stock on pallet {dup.pallet_number}.",
                code="duplicate_barcode",
                field="barcode",
            )
        now = timezone.now()
        try:
            with transaction.atomic():
                pallet = Pallet.objects.create(
                    pallet_number=pallet_number,
                    barcode=barcode,
                    item_name=item_name,
                    quantity=quantity,
                    location=loc,
                    loaded_at=now,
                    loaded_by=user,
                )
        except IntegrityError:
            # A concurrent request won the race between our checks and the insert.
            raise Conflict(
                "The location or pallet was taken by another operation. Refresh and retry.",
                code="concurrent_update",
            )
        StockMovement.objects.create(
            type=StockMovement.Type.LOAD, pallet=pallet, location=loc, performed_by=user, created_at=now
        )
        return pallet


def unload_pallet(*, user, location, expected_pallet_id=None) -> Pallet:
    """Return the pallet at `location` to A1; it leaves warehouse stock."""
    with transaction.atomic():
        loc = _get_storage_location_for_update(location)
        pallet = (
            Pallet.objects.select_for_update()
            .filter(location=loc, status=Pallet.Status.IN_STOCK)
            .first()
        )
        if pallet is None:
            raise Conflict(f"Location {loc.code} is already empty.", code="location_empty")
        if expected_pallet_id is not None and pallet.id != expected_pallet_id:
            raise Conflict(
                f"Location {loc.code} now holds a different pallet ({pallet.pallet_number}). "
                "Refresh before unloading.",
                code="location_changed",
            )
        now = timezone.now()
        pallet.status = Pallet.Status.UNLOADED
        pallet.unloaded_at = now
        pallet.unloaded_by = user
        pallet.save(update_fields=["status", "unloaded_at", "unloaded_by"])
        StockMovement.objects.create(
            type=StockMovement.Type.UNLOAD, pallet=pallet, location=loc, performed_by=user, created_at=now
        )
        return pallet


def occupancy_at(moment: datetime) -> int:
    """Number of storage locations holding a pallet at `moment`."""
    return (
        Pallet.objects.filter(loaded_at__lte=moment)
        .filter(Q(unloaded_at__isnull=True) | Q(unloaded_at__gt=moment))
        .count()
    )


def current_occupancy() -> int:
    return Pallet.objects.filter(status=Pallet.Status.IN_STOCK).count()


def occupancy_history(days: int = HISTORY_DAYS):
    """
    Past `days` days, oldest first. Previous days use the end-of-day (23:59:59.999999,
    server TIME_ZONE) count; today uses the live current count.
    """
    tz = timezone.get_current_timezone()
    today = timezone.localdate()
    result = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        if offset == 0:
            occupied, live = current_occupancy(), True
        else:
            end = timezone.make_aware(datetime.combine(day, time.max), tz)
            occupied, live = occupancy_at(end), False
        result.append(
            {
                "date": day.isoformat(),
                "occupied": occupied,
                "free": STORAGE_CAPACITY - occupied,
                "is_live": live,
            }
        )
    return result
