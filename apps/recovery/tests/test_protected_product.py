from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.db.models.deletion import ProtectedError
from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from apps.recovery.models import RecoveryRecord
from apps.recovery.views import (
    ProtectedProductError,
    RecoveryRecordViewSet,
    protected_reference_summary,
)


class ProtectedProductRecoveryTests(SimpleTestCase):
    def setUp(self):
        self.record = SimpleNamespace(
            module="inventory", model_name="product",
            status=RecoveryRecord.STATUS_DELETED, reference="TEST-SKU",
            branch=None, branch_id=5, object_id="42", snapshot={},
            save=MagicMock(),
        )
        self.product = MagicMock()
        self.product._state.db = "tenant_non_vat_5"
        self.view = RecoveryRecordViewSet()
        self.view.get_object = MagicMock(return_value=self.record)
        self.view._lock_record = MagicMock(return_value=self.record)
        self.view._get_object_instance = MagicMock(return_value=self.product)
        self.view._locked_product = MagicMock(return_value=self.product)
        self.view._require_empty_stock = MagicMock()
        self.view.get_serializer = MagicMock(return_value=SimpleNamespace(data={}))
        self.user = MagicMock()
        ref = SimpleNamespace(_meta=SimpleNamespace(verbose_name_plural="stock movements"))
        self.protected = ProtectedError("protected", [ref, ref])

    def test_summary_names_related_models(self):
        self.assertEqual(protected_reference_summary(self.protected), "stock movements: 2")

    @patch("apps.recovery.views.transaction.atomic", return_value=nullcontext())
    @patch("apps.recovery.views.Collector")
    def test_protected_delete_keeps_product_and_recovery(self, collector, atomic):
        collector.return_value.collect.side_effect = self.protected
        with self.assertRaises(ProtectedProductError):
            self.view._permanent_delete_record(self.record, self.user)
        self.product.delete.assert_not_called()
        self.record.save.assert_not_called()
        self.assertEqual(self.record.status, RecoveryRecord.STATUS_DELETED)
        collector.assert_called_once_with(using="tenant_non_vat_5")

    @patch("apps.recovery.views.AuditLog.objects.create")
    @patch("apps.recovery.views.transaction.atomic", return_value=nullcontext())
    @patch("apps.recovery.views.Collector")
    def test_archive_retains_original_and_records_distinct_status(self, collector, atomic, audit):
        collector.return_value.collect.side_effect = self.protected
        request = SimpleNamespace(data={"confirm": True}, user=self.user)
        response = self.view.permanent_archive.__wrapped__(self.view, request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.record.status, RecoveryRecord.STATUS_ARCHIVED)
        self.product.delete.assert_not_called()
        self.product.save.assert_not_called()
        self.view._require_empty_stock.assert_called_once_with(self.product)
        self.assertEqual(audit.call_args.kwargs["action"], "permanent_archive")
        with self.assertRaises(ValidationError):
            self.view._restore_record(self.record, self.user)

    def test_archive_requires_explicit_confirmation(self):
        request = SimpleNamespace(data={}, user=self.user)
        with self.assertRaises(ValidationError):
            self.view.permanent_archive.__wrapped__(self.view, request)
        self.record.save.assert_not_called()

    @patch("apps.recovery.views.transaction.atomic", return_value=nullcontext())
    @patch("apps.recovery.views.Collector")
    def test_archive_with_remaining_stock_is_blocked(self, collector, atomic):
        collector.return_value.collect.side_effect = self.protected
        self.view._require_empty_stock.side_effect = ValidationError("Stock remains")
        request = SimpleNamespace(data={"confirm": True}, user=self.user)
        with self.assertRaises(ValidationError):
            self.view.permanent_archive.__wrapped__(self.view, request)
        self.assertEqual(self.record.status, RecoveryRecord.STATUS_DELETED)
        self.record.save.assert_not_called()

    @patch("apps.recovery.views.AuditLog.objects.create")
    @patch("apps.recovery.views.transaction.atomic", return_value=nullcontext())
    @patch("apps.recovery.views.Collector")
    def test_unreferenced_product_can_be_hard_deleted_even_with_stock(self, collector, atomic, audit):
        self.view._require_empty_stock.side_effect = ValidationError("Stock remains")
        self.view._permanent_delete_record(self.record, self.user)
        self.view._require_empty_stock.assert_not_called()
        self.product.delete.assert_called_once_with(using="tenant_non_vat_5")
        self.assertEqual(self.record.status, RecoveryRecord.STATUS_PERMANENT)
