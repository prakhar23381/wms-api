from django.contrib.auth import authenticate
from django.db import connection
from django.http import JsonResponse
from rest_framework import mixins, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action, api_view, permission_classes, throttle_classes
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from . import services
from .models import STORAGE_CAPACITY, Location, Pallet, Shuttle, StockMovement, User
from .permissions import IsAdmin, IsAuditorOrAdmin, IsTechnicianOrAdmin
from .serializers import (
    LoadSerializer,
    LocationSerializer,
    LoginSerializer,
    MovementSerializer,
    PalletSerializer,
    SetPasswordSerializer,
    ShuttleSerializer,
    UnloadSerializer,
    UserAdminSerializer,
    UserSummarySerializer,
)


def health(request):
    """Unauthenticated readiness probe; also checks the database connection."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return JsonResponse({"status": "ok", "db": "ok"})
    except Exception:  # pragma: no cover - only on DB outage
        return JsonResponse({"status": "error", "db": "unavailable"}, status=503)


def root(request):
    return JsonResponse({"service": "warehouse-api", "health": "/health/", "api": "/api/"})


class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        ser = LoginSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        # ModelBackend rejects inactive users, so removed users cannot log in.
        user = authenticate(
            request, username=ser.validated_data["username"].strip(), password=ser.validated_data["password"]
        )
        if user is None:
            # 401 (not DRF's default 403 for header-less auth classes) so clients treat it as a login failure.
            return Response(
                {"detail": "Invalid username or password.", "code": "invalid_credentials", "field_errors": {}},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        token, _ = Token.objects.get_or_create(user=user)
        return Response({"token": token.key, "user": UserSummarySerializer(user).data})


@api_view(["POST"])
def logout(request):
    Token.objects.filter(user=request.user).delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET"])
def me(request):
    return Response(UserSummarySerializer(request.user).data)


def _locations_payload():
    locations = list(Location.objects.all())
    pallets = Pallet.objects.filter(status=Pallet.Status.IN_STOCK).select_related(
        "location", "loaded_by"
    )
    by_loc = {p.location_id: p for p in pallets}
    return LocationSerializer(locations, many=True, context={"pallets_by_location": by_loc}).data


@api_view(["GET"])
def locations(request):
    return Response(_locations_payload())


class PalletViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PalletSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        qs = Pallet.objects.select_related("location", "loaded_by", "unloaded_by")
        status_filter = self.request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter.upper())
        return qs


class LoadView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        ser = LoadSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        pallet = services.load_pallet(user=request.user, **ser.validated_data)
        return Response(
            {
                "detail": f"Pallet {pallet.pallet_number} loaded to {pallet.location.code}.",
                "pallet": PalletSerializer(pallet).data,
            },
            status=status.HTTP_201_CREATED,
        )


class UnloadView(APIView):
    permission_classes = [IsTechnicianOrAdmin]

    def post(self, request):
        ser = UnloadSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        pallet = services.unload_pallet(user=request.user, **ser.validated_data)
        return Response(
            {
                "detail": f"Pallet {pallet.pallet_number} unloaded from {pallet.location.code} to A1.",
                "pallet": PalletSerializer(pallet).data,
            }
        )


@api_view(["GET"])
def shuttle(request):
    obj = Shuttle.objects.order_by("id").first()
    if obj is None:
        raise NotFound("No shuttle configured. Run `python manage.py seed_demo`.")
    return Response(ShuttleSerializer(obj).data)


class DashboardView(APIView):
    permission_classes = [IsAuditorOrAdmin]

    def get(self, request):
        occupied = services.current_occupancy()
        in_stock = Pallet.objects.filter(status=Pallet.Status.IN_STOCK).select_related(
            "location", "loaded_by"
        ).order_by("location__row", "location__column")
        movements = StockMovement.objects.select_related("pallet", "location", "performed_by")[:20]
        return Response(
            {
                "total_storage": STORAGE_CAPACITY,
                "occupied": occupied,
                "free": STORAGE_CAPACITY - occupied,
                "occupancy_pct": round(occupied * 100 / STORAGE_CAPACITY, 1),
                "history": services.occupancy_history(),
                "history_definition": (
                    "Past days: storage locations occupied at end of day (23:59:59, "
                    f"{services.timezone.get_current_timezone_name()}). Today: live current count."
                ),
                "in_stock_pallets": PalletSerializer(in_stock, many=True).data,
                "recent_movements": MovementSerializer(movements, many=True).data,
            }
        )


class UserViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Admin-only user management. Access is removed by deactivation (audit history is kept)."""

    queryset = User.objects.order_by("username")
    serializer_class = UserAdminSerializer
    permission_classes = [IsAdmin]
    http_method_names = ["get", "post", "patch"]

    def perform_update(self, serializer):
        user = serializer.save()
        if not user.is_active:
            Token.objects.filter(user=user).delete()

    @action(detail=True, methods=["post"], url_path="set-password")
    def set_password(self, request, pk=None):
        user = self.get_object()
        ser = SetPasswordSerializer(data=request.data, context={"user": user})
        ser.is_valid(raise_exception=True)
        user.set_password(ser.validated_data["password"])
        user.save(update_fields=["password"])
        if user.pk != request.user.pk:
            Token.objects.filter(user=user).delete()  # force re-login with the new password
        return Response(status=status.HTTP_204_NO_CONTENT)
