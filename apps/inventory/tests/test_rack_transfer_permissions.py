from types import SimpleNamespace
from unittest.mock import patch
from django.test import SimpleTestCase
from rest_framework.exceptions import PermissionDenied
from apps.accounts.permission_catalog import all_permission_codes
from apps.inventory.rack_transfer import rack_transfer_request


class RackTransferPermissionTests(SimpleTestCase):
    def request(self, method, codes=(), admin=False):
        user = SimpleNamespace(is_authenticated=True, is_superuser=admin,
                               has_operation_permission=lambda code: code in codes)
        return SimpleNamespace(user=user, method=method)

    def test_catalog(self):
        self.assertIn("inventory.rack_transfers.view", all_permission_codes())
        self.assertIn("inventory.rack_transfers.create", all_permission_codes())

    def test_old_stock_transfer_permission_does_not_grant_rack_access(self):
        for method in ("GET", "POST"):
            with self.assertRaises(PermissionDenied):
                rack_transfer_request(self.request(method, ("inventory.transfers.view", "inventory.transfers.create")))

    def test_view_only(self):
        codes = ("inventory.rack_transfers.view",)
        with patch("apps.inventory.rack_transfer.get_transfer_options", return_value={"ok": True}):
            self.assertEqual(rack_transfer_request(self.request("GET", codes)), {"ok": True})
        with self.assertRaises(PermissionDenied):
            rack_transfer_request(self.request("POST", codes))

    def test_create_requires_view(self):
        with self.assertRaises(PermissionDenied):
            rack_transfer_request(self.request("POST", ("inventory.rack_transfers.create",)))

    def test_create_and_admin(self):
        with patch("apps.inventory.rack_transfer.execute_transfer", return_value={"ok": True}):
            self.assertEqual(rack_transfer_request(self.request("POST", ("inventory.rack_transfers.view", "inventory.rack_transfers.create"))), {"ok": True})
            self.assertEqual(rack_transfer_request(self.request("POST", admin=True)), {"ok": True})
