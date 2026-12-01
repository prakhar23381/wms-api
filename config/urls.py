from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from warehouse import views

router = DefaultRouter(trailing_slash=True)
router.register("pallets", views.PalletViewSet, basename="pallet")
router.register("users", views.UserViewSet, basename="user")

api = [
    path("auth/login/", views.LoginView.as_view()),
    path("auth/logout/", views.logout),
    path("auth/me/", views.me),
    path("locations/", views.locations),
    path("operations/load/", views.LoadView.as_view()),
    path("operations/unload/", views.UnloadView.as_view()),
    path("shuttle/", views.shuttle),
    path("dashboard/", views.DashboardView.as_view()),
    path("", include(router.urls)),
]

urlpatterns = [
    path("", views.root),
    path("health/", views.health),
    path("api/", include(api)),
    path("django-admin/", admin.site.urls),
]
