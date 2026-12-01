from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models import Q
from django.utils import timezone

GRID_COLUMNS = "ABCDE"
GRID_ROWS = range(1, 6)
TRANSFER_POINT = "A1"
STORAGE_CAPACITY = len(GRID_COLUMNS) * len(GRID_ROWS) - 1  # 24


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        AUDITOR = "auditor", "Auditor"
        TECHNICIAN = "technician", "Technician"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.AUDITOR)

    def save(self, *args, **kwargs):
        # Superusers created via `createsuperuser` are always admins.
        if self.is_superuser:
            self.role = self.Role.ADMIN
        super().save(*args, **kwargs)


class Location(models.Model):
    code = models.CharField(max_length=2, unique=True)
    column = models.CharField(max_length=1)
    row = models.PositiveSmallIntegerField()
    is_transfer_point = models.BooleanField(default=False)

    class Meta:
        ordering = ["row", "column"]

    def __str__(self):
        return self.code


class Pallet(models.Model):
    class Status(models.TextChoices):
        IN_STOCK = "IN_STOCK", "In stock"
        UNLOADED = "UNLOADED", "Unloaded"

    pallet_number = models.CharField(max_length=32)
    barcode = models.CharField(max_length=64)
    item_name = models.CharField(max_length=120)
    quantity = models.PositiveIntegerField()
    # While IN_STOCK this is the current location; after unload it is the last storage location.
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="pallets")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.IN_STOCK)
    loaded_at = models.DateTimeField(default=timezone.now)
    unloaded_at = models.DateTimeField(null=True, blank=True)
    loaded_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    unloaded_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["-loaded_at"]
        constraints = [
            # Database-enforced invariant: a storage location holds at most one in-stock pallet.
            models.UniqueConstraint(
                fields=["location"], condition=Q(status="IN_STOCK"), name="one_pallet_per_location"
            ),
            models.UniqueConstraint(
                fields=["pallet_number"],
                condition=Q(status="IN_STOCK"),
                name="unique_in_stock_pallet_number",
            ),
            models.UniqueConstraint(
                fields=["barcode"], condition=Q(status="IN_STOCK"), name="unique_in_stock_barcode"
            ),
            models.CheckConstraint(condition=Q(quantity__gte=1), name="pallet_quantity_positive"),
        ]

    def __str__(self):
        return f"{self.pallet_number} @ {self.location_id}"


class StockMovement(models.Model):
    class Type(models.TextChoices):
        LOAD = "LOAD", "Load"
        UNLOAD = "UNLOAD", "Unload"

    type = models.CharField(max_length=6, choices=Type.choices)
    pallet = models.ForeignKey(Pallet, on_delete=models.PROTECT, related_name="movements")
    location = models.ForeignKey(Location, on_delete=models.PROTECT, related_name="movements")
    performed_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="movements"
    )
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "-id"]


class Shuttle(models.Model):
    class Status(models.TextChoices):
        IDLE = "IDLE", "Idle"
        BUSY = "BUSY", "Busy"
        CHARGING = "CHARGING", "Charging"
        OFFLINE = "OFFLINE", "Offline"

    identifier = models.CharField(max_length=32, unique=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.IDLE)
    battery_percent = models.PositiveSmallIntegerField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(battery_percent__gte=0) & Q(battery_percent__lte=100),
                name="shuttle_battery_0_100",
            )
        ]

    def __str__(self):
        return self.identifier
