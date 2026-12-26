from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import User
from apps.accounts.permissions import RoleOperationPermission
from apps.common.permissions import ERPProjectPermission
from apps.inventory.views import ProductViewSet
from apps.suppliers.models import Supplier


class ProductSupplierOptionsTests(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.branch = SimpleNamespace(pk=5, branch_code="SHOP", branch_name="Shop", tax_mode="VAT")
        self.other = SimpleNamespace(pk=6, branch_code="OTHER", branch_name="Other", tax_mode="NON_VAT")

    def user(self, *permissions):
        return User(username="inventory-user", email="inv@example.com",
                    branch_id=5, is_active=True, permissions=list(permissions))

    def request(self, action, user, branch=5):
        handler = getattr(ProductViewSet, action)
        view = ProductViewSet.as_view({"get": action}, **handler.kwargs)
        route = action.replace("_", "-")
        request = self.factory.get(f"/api/products/{route}/", {"branch": branch})
        if user is not None:
            force_authenticate(request, user=user)
        return view(request)

    @patch("apps.inventory.views._inventory_request_scope")
    @patch.object(Supplier.objects, "using")
    def test_inventory_creator_can_read_minimal_active_supplier_options(self, using, scope):
        scope.return_value = (self.branch, "tenant_vat_5")
        rows = [{"id": 11, "supplier_name": "Supplier A", "supplier_code": "SUP-A"}]
        query = using.return_value.filter.return_value.order_by.return_value
        query.values.return_value = rows
        response = self.request("supplier_options", self.user("inventory.products.create"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, rows)
        using.assert_called_once_with("tenant_vat_5")
        using.return_value.filter.assert_called_once_with(branch_id=5, is_deleted=False, is_active=True)
        query.values.assert_called_once_with("id", "supplier_name", "supplier_code")

    @patch("apps.inventory.views._inventory_request_scope")
    @patch.object(Supplier.objects, "using")
    def test_cross_branch_lookup_denied_before_query(self, using, scope):
        scope.return_value = (self.other, "tenant_non_vat_6")
        response = self.request("supplier_options", self.user("inventory.products.edit"), branch=6)
        self.assertEqual(response.status_code, 403)
        using.assert_not_called()

    @patch("apps.inventory.views._inventory_request_scope")
    def test_no_create_or_edit_permission_denied(self, scope):
        for user in (self.user("inventory.products.view"), self.user("purchase.suppliers.view")):
            response = self.request("supplier_options", user)
            self.assertEqual(response.status_code, 403)
        scope.assert_not_called()

    @patch("apps.inventory.views._inventory_request_scope")
    def test_anonymous_denied(self, scope):
        self.assertIn(self.request("supplier_options", None).status_code, (401, 403))
        scope.assert_not_called()

    @patch("apps.inventory.views.Branch.objects.using")
    def test_form_branches_returns_only_assigned_branch(self, using):
        using.return_value.filter.return_value.order_by.return_value = [self.branch, self.other]
        response = self.request("form_branches", self.user("inventory.products.create"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [{
            "id": 5, "branch_code": "SHOP", "branch_name": "Shop", "tax_mode": "VAT",
        }])
        using.assert_called_once_with("default")

    def test_suppliers_management_uses_catalog_permission_in_both_layers(self):
        view = SimpleNamespace(action="list")
        request = SimpleNamespace(method="GET", path="/api/suppliers/",
                                  user=self.user("purchase.suppliers.view"))
        self.assertTrue(RoleOperationPermission().has_permission(request, view))
        self.assertTrue(ERPProjectPermission().has_permission(request, view))
        request.user = self.user("inventory.products.create")
        self.assertFalse(RoleOperationPermission().has_permission(request, view))
        self.assertFalse(ERPProjectPermission().has_permission(request, view))
