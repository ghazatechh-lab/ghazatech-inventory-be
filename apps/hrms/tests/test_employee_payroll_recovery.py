from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.branches.models import Branch
from apps.hrms.models import Employee, PayrollEntry, PayrollRun
from apps.hrms.payroll_visibility import (
    deleted_employee_ids, lock_visible_employees, visible_employees,
    visible_payroll, visible_payroll_runs,
)
from apps.hrms.serializers import PayrollRunSerializer
from apps.hrms.views import EmployeeViewSet, PayrollEntryViewSet, PayrollRunViewSet
from apps.recovery.models import RecoveryRecord
from apps.recovery.views import RecoveryRecordViewSet


class EmployeePayrollRecoveryTests(TestCase):
    databases = {"default"}

    def setUp(self):
        self.branch = Branch.objects.using("default").create(
            branch_code="PAYROLL_TEST_VAT", branch_name="Payroll test branch", tax_mode="VAT",
        )
        self.other_branch = Branch.objects.using("default").create(
            branch_code="PAYROLL_TEST_NONVAT", branch_name="Other payroll branch", tax_mode="NON_VAT",
        )
        self.admin = get_user_model().objects.using("default").create(
            username="payroll-recovery-admin", email="payroll-recovery@example.invalid", is_superuser=True,
        )
        self.genuine = Employee.objects.using("default").create(first_name="Biplab", employee_code="PAY_REAL", branch=self.branch, joining_date=date(2025, 1, 1))
        self.duplicate = Employee.objects.using("default").create(first_name="Biplab", employee_code="PAY_DUP", branch=self.branch, joining_date=date(2025, 1, 1))
        self.other = Employee.objects.using("default").create(first_name="Biplab", employee_code="PAY_OTHER", branch=self.other_branch, joining_date=date(2025, 1, 1))
        self.run = PayrollRun.objects.using("default").create(branch=self.branch, period="2026-11", total_gross=Decimal("1800"), total_net=Decimal("1800"))
        self.real_entry = self.entry(self.genuine, self.run, "2026-11", "1000")
        self.duplicate_entry = self.entry(self.duplicate, self.run, "2026-11", "800")
        self.only_run = PayrollRun.objects.using("default").create(branch=self.branch, period="2026-10", total_gross=Decimal("500"), total_net=Decimal("500"))
        self.only_entry = self.entry(self.duplicate, self.only_run, "2026-10", "500", status="PAID")
        self.other_entry = self.entry(self.other, None, "2026-11", "900")
        self.factory = APIRequestFactory()

    def entry(self, employee, run, period, amount, status="PENDING"):
        return PayrollEntry.objects.using("default").create(
            employee=employee, branch=employee.branch, payroll_run=run, period=period,
            gross_salary=Decimal(amount), net_salary=Decimal(amount), status=status,
        )

    def delete_duplicate(self):
        request = self.factory.delete("/api/hrms/employees/", HTTP_X_BRANCH_ID=str(self.branch.pk))
        force_authenticate(request, user=self.admin)
        response = EmployeeViewSet.as_view({"delete": "destroy"})(request, pk=self.duplicate.pk)
        self.assertEqual(response.status_code, 200, response.data)
        return RecoveryRecord.objects.using("default").get(module="hrms", model_name="employee", object_id=str(self.duplicate.pk), status="DELETED")

    def test_duplicate_deletion_preserves_genuine_and_other_branch(self):
        self.delete_duplicate()
        self.assertEqual(deleted_employee_ids(), {self.duplicate.pk})
        self.assertCountEqual(visible_employees(Employee.objects.using("default").all()).values_list("pk", flat=True), [self.genuine.pk, self.other.pk])
        self.assertCountEqual(visible_payroll(PayrollEntry.objects.using("default").all()).values_list("pk", flat=True), [self.real_entry.pk, self.other_entry.pk])
        self.assertEqual(PayrollEntry.objects.using("default").filter(employee=self.duplicate).count(), 2)
        self.only_entry.refresh_from_db(using="default")
        self.assertEqual(self.only_entry.status, "PAID")
        self.assertEqual(self.only_entry.net_salary, Decimal("500"))

    def test_existing_recovery_marker_hides_payroll(self):
        RecoveryRecord.objects.using("default").create(module="hrms", model_name="employee", object_id=str(self.duplicate.pk), status="DELETED", deleted_at=timezone.now(), branch=self.branch)
        self.assertFalse(visible_payroll(PayrollEntry.objects.using("default").all()).filter(employee=self.duplicate).exists())
        self.assertTrue(PayrollEntry.objects.using("default").filter(employee=self.duplicate).exists())

    def test_run_totals_and_restoration(self):
        record = self.delete_duplicate()
        self.assertFalse(visible_payroll_runs(PayrollRun.objects.using("default").all()).filter(pk=self.only_run.pk).exists())
        self.assertTrue(visible_payroll_runs(PayrollRun.objects.using("default").all()).filter(pk=self.run.pk).exists())
        data = PayrollRunSerializer(self.run).data
        self.assertEqual([row["id"] for row in data["entries"]], [self.real_entry.pk])
        self.assertEqual(Decimal(data["total_net"]), Decimal("1000"))
        self.run.refresh_from_db(using="default")
        self.assertEqual(self.run.total_net, Decimal("1800"))
        RecoveryRecordViewSet()._restore_record(record, self.admin)
        self.assertEqual(visible_payroll(PayrollEntry.objects.using("default").filter(employee=self.duplicate)).count(), 2)
        self.assertTrue(visible_payroll_runs(PayrollRun.objects.using("default").all()).filter(pk=self.only_run.pk).exists())
        self.assertEqual(Decimal(PayrollRunSerializer(self.run).data["total_net"]), Decimal("1800"))

    def test_deleted_payroll_not_retrievable_or_mutable(self):
        self.delete_duplicate()
        request = self.factory.get("/api/hrms/payroll/", HTTP_X_BRANCH_ID=str(self.branch.pk))
        force_authenticate(request, user=self.admin)
        response = PayrollEntryViewSet.as_view({"get": "retrieve"})(request, pk=self.duplicate_entry.pk)
        self.assertEqual(response.status_code, 404)
        with self.assertRaises(ValidationError):
            lock_visible_employees([self.duplicate.pk])
        lock_visible_employees([self.genuine.pk])
        with self.assertRaises(ValidationError):
            PayrollRunViewSet().perform_destroy(self.run)
        self.assertTrue(PayrollRun.objects.using("default").filter(pk=self.run.pk).exists())

    def test_deleted_employee_excluded_from_eligibility_and_generation(self):
        self.delete_duplicate()
        period = timezone.localdate().strftime("%Y-%m")
        request = self.factory.get("/api/hrms/payroll-runs/eligible-employees/", {"period": period}, HTTP_X_BRANCH_ID=str(self.branch.pk))
        force_authenticate(request, user=self.admin)
        response = PayrollRunViewSet.as_view({"get": "eligible_employees"})(request)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([row["id"] for row in response.data["data"]], [self.genuine.pk])
        before = PayrollEntry.objects.using("default").count()
        request = self.factory.post("/api/hrms/payroll-runs/generate/", {"period": period, "payroll_date": timezone.localdate().isoformat(), "branch": self.branch.pk, "employee_ids": [self.duplicate.pk]}, format="json", HTTP_X_BRANCH_ID=str(self.branch.pk))
        force_authenticate(request, user=self.admin)
        response = PayrollRunViewSet.as_view({"post": "generate"})(request)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(PayrollEntry.objects.using("default").count(), before)

    def test_inactive_employee_does_not_lose_historical_payroll(self):
        self.genuine.is_active = False
        self.genuine.save(using="default", update_fields=["is_active"])
        self.assertTrue(visible_payroll(PayrollEntry.objects.using("default").all()).filter(pk=self.real_entry.pk).exists())

    def test_summary_excludes_duplicate_and_other_branch(self):
        self.delete_duplicate()
        request = self.factory.get("/api/hrms/payroll-runs/summary/", {"period": "2026-11"}, HTTP_X_BRANCH_ID=str(self.branch.pk))
        force_authenticate(request, user=self.admin)
        response = PayrollRunViewSet.as_view({"get": "summary"})(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Decimal(response.data["data"]["total_net"]), Decimal("1000"))
        self.assertEqual(response.data["data"]["employees_on_payroll"], 1)

    def test_permanent_delete_only_via_explicit_recovery_removes_owned_rows(self):
        record = self.delete_duplicate()
        # This is a disposable test DB; do not repeat on live paid records.
        RecoveryRecordViewSet()._permanent_delete_record(record, self.admin)
        self.assertFalse(Employee.objects.using("default").filter(pk=self.duplicate.pk).exists())
        self.assertFalse(PayrollEntry.objects.using("default").filter(pk=self.duplicate_entry.pk).exists())
        self.assertFalse(PayrollRun.objects.using("default").filter(pk=self.only_run.pk).exists())
        self.assertTrue(PayrollEntry.objects.using("default").filter(pk=self.real_entry.pk).exists())
        self.run.refresh_from_db(using="default")
        self.assertEqual(self.run.total_net, Decimal("1000"))

    def test_export_excludes_deleted_employee_but_keeps_original(self):
        self.delete_duplicate()
        request = self.factory.get("/api/hrms/payroll-runs/export/", {"period": "2026-11", "branch": self.branch.pk}, HTTP_X_BRANCH_ID=str(self.branch.pk))
        force_authenticate(request, user=self.admin)
        response = PayrollRunViewSet.as_view({"get": "export"})(request)
        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8-sig")
        self.assertIn("PAY_REAL", content)
        self.assertNotIn("PAY_DUP", content)
        self.assertNotIn("PAY_OTHER", content)

    def test_foreign_database_marker_does_not_hide_central_employee(self):
        RecoveryRecord.objects.using("default").create(
            module="hrms", model_name="employee", object_id=str(self.genuine.pk),
            status="DELETED", deleted_at=timezone.now(), branch=self.branch,
            snapshot={"__recovery_source_db": "tenant_vat_999"},
        )
        self.assertTrue(visible_payroll(PayrollEntry.objects.using("default").all()).filter(pk=self.real_entry.pk).exists())
