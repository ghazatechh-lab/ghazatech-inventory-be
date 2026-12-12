"""Payroll inherits the employee's Recovery Centre deletion state.

HRMS is stored in the central default database. Do not hide underlying rows
from model managers: recovery, financial reconciliation and restoration need
access to the original records and their related payment/loan records.
"""
from decimal import Decimal

from django.db.models import Q, Sum
from rest_framework.exceptions import ValidationError

from apps.recovery.models import RecoveryRecord


def deleted_employee_ids():
    records = RecoveryRecord.objects.using("default").filter(
        module="hrms", model_name="employee", status=RecoveryRecord.STATUS_DELETED,
    ).values_list("object_id", "snapshot")
    ids = set()
    for value, snapshot in records:
        # Old recovery snapshots may omit the alias; HRMS was central in those
        # versions as well. Never match another database's numeric ID.
        if (snapshot or {}).get("__recovery_source_db", "default") not in (None, "", "default"):
            continue
        try:
            ids.add(int(value))
        except (ValueError, TypeError):
            continue
    return ids


def visible_employees(queryset):
    return queryset.exclude(pk__in=deleted_employee_ids())


def visible_payroll(queryset):
    return queryset.exclude(employee_id__in=deleted_employee_ids())


def visible_payroll_runs(queryset):
    from .models import PayrollEntry
    deleted = deleted_employee_ids()
    entries = PayrollEntry.objects.using("default").exclude(payroll_run_id=None)
    hidden_runs = entries.filter(employee_id__in=deleted).values("payroll_run_id")
    visible_runs = entries.exclude(employee_id__in=deleted).values("payroll_run_id")
    # Preserve existing empty draft runs. Hide only runs with deleted employees
    # and no visible entries. Keep runs shared by active and deleted employees.
    return queryset.filter(~Q(pk__in=hidden_runs) | Q(pk__in=visible_runs))


def lock_visible_employees(employee_ids):
    """Call inside an atomic default-DB transaction before payroll mutations."""
    from .models import Employee
    ids = {pk for pk in employee_ids if pk is not None}
    if not ids:
        return
    locked = set(Employee.objects.using("default").select_for_update().filter(
        pk__in=ids,
    ).order_by("pk").values_list("pk", flat=True))
    if locked != ids or ids.intersection(deleted_employee_ids()):
        raise ValidationError({"employee": "A selected employee is deleted or no longer exists. Restore the employee before changing payroll."})


def record_payroll_visibility(employee, action):
    """Record inherited deletion/restoration in the existing history system."""
    from .models import PayrollEntry
    from apps.audit_logs.record_history import schedule_event
    for entry in PayrollEntry.objects.using("default").filter(employee_id=employee.pk):
        schedule_event(entry, "default", action, commit_using="default")


def refresh_runs_after_permanent_delete(run_ids):
    """Repair only affected run summaries after explicit Recovery hard deletion.

    Remaining payroll entries are preserved, including those of other deleted
    employees. Their visibility is still determined by the parent recovery state.
    This does not reverse accounting entries or settlement records.
    """
    from .models import PayrollEntry, PayrollRun
    for run in PayrollRun.objects.using("default").select_for_update().filter(pk__in=run_ids).order_by("pk"):
        entries = PayrollEntry.objects.using("default").filter(payroll_run_id=run.pk)
        if not entries.exists():
            run.delete(using="default")
            continue
        totals = entries.aggregate(gross=Sum("gross_salary"), deductions=Sum("deductions"), advance=Sum("advance_deduction"), net=Sum("net_salary"))
        run.total_gross = totals["gross"] or Decimal("0.00")
        run.total_deductions = totals["deductions"] or Decimal("0.00")
        run.total_advance_deduction = totals["advance"] or Decimal("0.00")
        run.total_net = totals["net"] or Decimal("0.00")
        statuses = set(entries.values_list("status", flat=True))
        if statuses == {"PAID"}:
            run.status = "COMPLETED"
            run.paid_by = next(iter(entries.filter(status="PAID").exclude(paid_by="").order_by("pk").values_list("paid_by", flat=True)[:1]), "")
        else:
            run.paid_by = ""
            if "PROCESSING" in statuses:
                run.status = "PROCESSING"
            elif "FAILED" in statuses:
                run.status = "FAILED"
            elif statuses == {"CANCELLED"}:
                run.status = "CANCELLED"
            else:
                run.status = "DRAFT"
        run.save(using="default", update_fields=["total_gross", "total_deductions", "total_advance_deduction", "total_net", "status", "paid_by", "updated_at"])
