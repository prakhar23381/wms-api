from django.contrib.auth import password_validation
from rest_framework import serializers

from .models import Location, Pallet, Shuttle, StockMovement, User


class UserSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "role"]


class PalletSerializer(serializers.ModelSerializer):
    location = serializers.CharField(source="location.code", read_only=True)
    loaded_by = serializers.CharField(source="loaded_by.username", read_only=True, default=None)
    unloaded_by = serializers.CharField(source="unloaded_by.username", read_only=True, default=None)

    class Meta:
        model = Pallet
        fields = [
            "id",
            "pallet_number",
            "barcode",
            "item_name",
            "quantity",
            "location",
            "status",
            "loaded_at",
            "loaded_by",
            "unloaded_at",
            "unloaded_by",
        ]


class LocationSerializer(serializers.ModelSerializer):
    pallet = serializers.SerializerMethodField()

    class Meta:
        model = Location
        fields = ["code", "row", "column", "is_transfer_point", "pallet"]

    def get_pallet(self, obj):
        pallet = self.context.get("pallets_by_location", {}).get(obj.id)
        return PalletSerializer(pallet).data if pallet else None


class MovementSerializer(serializers.ModelSerializer):
    pallet_number = serializers.CharField(source="pallet.pallet_number", read_only=True)
    item_name = serializers.CharField(source="pallet.item_name", read_only=True)
    location = serializers.CharField(source="location.code", read_only=True)
    performed_by = serializers.CharField(source="performed_by.username", read_only=True, default=None)

    class Meta:
        model = StockMovement
        fields = ["id", "type", "pallet_number", "item_name", "location", "performed_by", "created_at"]


class ShuttleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Shuttle
        fields = ["identifier", "status", "battery_percent", "updated_at"]


class LoadSerializer(serializers.Serializer):
    pallet_number = serializers.RegexField(
        r"^[A-Z0-9][A-Z0-9-]*$",
        max_length=32,
        error_messages={"invalid": "Use letters, digits and hyphens only (e.g. P-1001)."},
    )
    barcode = serializers.RegexField(
        r"^[A-Za-z0-9-]+$",
        min_length=4,
        max_length=64,
        error_messages={"invalid": "Use letters, digits and hyphens only (4-64 characters)."},
    )
    item_name = serializers.CharField(max_length=120, trim_whitespace=True)
    quantity = serializers.IntegerField(min_value=1, max_value=100000)
    location = serializers.CharField(max_length=2)

    def to_internal_value(self, data):
        # Normalise before field validation: trim, uppercase pallet number and location.
        if hasattr(data, "copy"):
            data = data.copy()
            for key in ("pallet_number", "location"):
                if isinstance(data.get(key), str):
                    data[key] = data[key].strip().upper()
            if isinstance(data.get("barcode"), str):
                data["barcode"] = data["barcode"].strip()
        return super().to_internal_value(data)


class UnloadSerializer(serializers.Serializer):
    location = serializers.CharField(max_length=2)
    expected_pallet_id = serializers.IntegerField(required=False, allow_null=True)


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(trim_whitespace=False)


ASSIGNABLE_ROLES = [User.Role.AUDITOR, User.Role.TECHNICIAN]


class UserAdminSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False, required=False)

    class Meta:
        model = User
        fields = ["id", "username", "role", "is_active", "date_joined", "last_login", "password"]
        read_only_fields = ["id", "date_joined", "last_login"]

    def validate_username(self, value):
        value = value.strip()
        qs = User.objects.filter(username__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A user with that username already exists.")
        return value

    def validate_role(self, value):
        # Admins assign auditor or technician roles; admin accounts are provisioned by seed/createsuperuser.
        if value not in ASSIGNABLE_ROLES:
            raise serializers.ValidationError("Role must be 'auditor' or 'technician'.")
        return value

    def validate(self, attrs):
        request = self.context["request"]
        if self.instance is None:
            if not attrs.get("password"):
                raise serializers.ValidationError({"password": ["Password is required."]})
        if self.instance is not None:
            if "password" in attrs:
                raise serializers.ValidationError(
                    {"password": ["Use the set-password endpoint to change passwords."]}
                )
            if self.instance.pk == request.user.pk and (
                "role" in attrs or attrs.get("is_active") is False
            ):
                raise serializers.ValidationError(
                    "You cannot change your own role or remove your own access."
                )
            if self.instance.role == User.Role.ADMIN and "role" in attrs:
                raise serializers.ValidationError("Admin accounts cannot be re-assigned a role here.")
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password")
        user = User(**validated_data)
        _validate_password(password, user)
        user.set_password(password)
        user.save()
        return user


def _validate_password(password, user):
    try:
        password_validation.validate_password(password, user)
    except Exception as exc:  # django ValidationError -> DRF ValidationError
        raise serializers.ValidationError({"password": list(getattr(exc, "messages", [str(exc)]))})


class SetPasswordSerializer(serializers.Serializer):
    password = serializers.CharField(trim_whitespace=False)

    def validate(self, attrs):
        _validate_password(attrs["password"], self.context["user"])
        return attrs
