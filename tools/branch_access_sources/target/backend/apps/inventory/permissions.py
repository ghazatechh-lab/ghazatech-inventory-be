from rest_framework.permissions import BasePermission, SAFE_METHODS
from apps.common.permission_helpers import is_admin_user


class IsBranchUser(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)


class ReferenceDataPermission(BasePermission):
    """Enforce the per-user inventory CRUD permission, not the Admin role.

    Tenant isolation is enforced separately in _inventory_request_scope.
    """
    message = "You do not have permission for this inventory operation."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated or not user.is_active:
            return False
        if is_admin_user(user):
            return True
        resource = {
            "CategoryViewSet": "inventory.categories",
            "BrandViewSet": "inventory.brands",
            "RackViewSet": "inventory.racks",
            "RackAllocationViewSet": "inventory.racks",
        }.get(type(view).__name__)
        if not resource:
            return False
        action = {"POST": "create", "PUT": "edit", "PATCH": "edit", "DELETE": "delete"}.get(request.method, "view")
        return user.has_operation_permission(f"{resource}.{action}")
