from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import Location, Pallet, Shuttle, StockMovement, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "role", "is_active", "is_superuser")
    fieldsets = BaseUserAdmin.fieldsets + (("Warehouse", {"fields": ("role",)}),)


admin.site.register(Location)
admin.site.register(Pallet)
admin.site.register(StockMovement)
admin.site.register(Shuttle)
