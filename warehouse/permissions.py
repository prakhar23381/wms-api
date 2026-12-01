from rest_framework.permissions import BasePermission

from .models import User


class HasRole(BasePermission):
    """Allow authenticated, active users whose role is in `roles`."""

    roles: tuple[str, ...] = ()
    message = "Your role does not permit this action."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_active and user.role in self.roles)


class IsAdmin(HasRole):
    roles = (User.Role.ADMIN,)


class IsTechnicianOrAdmin(HasRole):
    roles = (User.Role.TECHNICIAN, User.Role.ADMIN)


class IsAuditorOrAdmin(HasRole):
    roles = (User.Role.AUDITOR, User.Role.ADMIN)
