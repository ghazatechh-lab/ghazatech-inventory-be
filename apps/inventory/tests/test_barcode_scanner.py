from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.exceptions import PermissionDenied

from apps.accounts.permission_catalog import all_permission_codes
from apps.inventory.barcode_scanner import (
    VIEW, SCAN, attribute_values, barcode_scan, resolve_branches, stock_totals,
)


def user(*codes, admin=False, branch_id=2):
    return SimpleNamespace(
        is_authenticated=True, is_superuser=admin, branch_id=branch_id,
        has_operation_permission=lambda code: code in codes,
    )


class BarcodeScannerTests(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()

    def call(self, actor, code="ABC-123", branch="2"):
        req = self.factory.get("/api/inventory/barcode-scanner/", {"code": code, "branch": branch})
        force_authenticate(req, user=actor)
        return barcode_scan(req)

    def test_catalog(self):
        self.assertIn(VIEW, all_permission_codes())
        self.assertIn(SCAN, all_permission_codes())

    def test_both_permissions_required(self):
        for actor in (user(), user(VIEW), user(SCAN), user("inventory.products.view")):
            with patch("apps.inventory.barcode_scanner.resolve_branches") as resolver:
                self.assertEqual(self.call(actor).status_code, 403)
                resolver.assert_not_called()

    def test_excluded_branch_denied_before_query(self):
        request = SimpleNamespace(user=user(VIEW, SCAN), query_params={"branch": "5"}, headers={})
        with patch("apps.inventory.barcode_scanner.Branch.objects.using") as db:
            with self.assertRaises(PermissionDenied):
                resolve_branches(request)
            db.assert_not_called()

    def test_blank_code_is_invalid(self):
        self.assertEqual(self.call(user(VIEW, SCAN), " ").status_code, 400)

    @patch("apps.inventory.barcode_scanner.product_result")
    @patch("apps.inventory.barcode_scanner.Product.objects.using")
    @patch("apps.inventory.barcode_scanner.register_branch_connection")
    @patch("apps.inventory.barcode_scanner.resolve_branches")
    def test_exact_lookup_in_physical_tenant(self, branches, register, using, serialize):
        branches.return_value = [SimpleNamespace(pk=2, tax_mode="VAT")]
        register.return_value = "tenant_vat_2"
        scoped = using.return_value.filter.return_value
        matched = scoped.filter.return_value
        product = SimpleNamespace(pk=1)
        matched.order_by.return_value = [product]
        serialize.return_value = {"resource_key": "2:1"}
        response = self.call(user(VIEW, SCAN))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["data"]["results"], [{"resource_key": "2:1"}])
        register.assert_called_once_with(2, "VAT")
        using.assert_called_once_with("tenant_vat_2")
        using.return_value.filter.assert_called_once_with(branch_id=2, is_deleted=False)
        query = scoped.filter.call_args.args[0]
        self.assertEqual(query.connector, "OR")
        self.assertEqual(set(query.children), {("sku", "ABC-123"), ("barcode", "ABC-123")})

    @patch("apps.inventory.barcode_scanner.resolve_branches", return_value=[])
    def test_no_match_and_admin(self, _branches):
        for actor in (user(VIEW, SCAN), user(admin=True)):
            res = self.call(actor)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.data["data"]["results"], [])

    def test_stock_totals(self):
        stocks = [
            SimpleNamespace(current_stock=100, reserved_stock=10, total_available_quantity=90),
            SimpleNamespace(current_stock=80, reserved_stock=10, total_available_quantity=70),
        ]
        self.assertEqual(stock_totals(stocks), {
            "available_quantity": 160, "reserved_quantity": 20, "total_stock": 180,
        })

    def test_only_recorded_attributes(self):
        variants = [SimpleNamespace(attributes={"Part No": "F3YGT", "Quality": "Original"}),
                    SimpleNamespace(attributes={"part_number": "F3YGT"})]
        self.assertEqual(attribute_values(variants, {"partno", "partnumber"}), ["F3YGT"])
        self.assertEqual(attribute_values(variants, {"quality"}), ["Original"])
        self.assertEqual(attribute_values([], {"quality"}), [])
