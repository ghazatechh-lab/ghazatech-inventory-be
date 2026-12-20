import csv
from collections import Counter

from django.contrib.contenttypes.models import ContentType
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.db.models.deletion import Collector, ProtectedError, RestrictedError
from django.http import HttpResponse
from datetime import timedelta

from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response

from apps.audit_logs.models import AuditLog

from .models import RecoveryRecord, RecoverySettings
from .serializers import RecoveryRecordSerializer, RecoverySettingsSerializer
from .branching import source_database_for_record
from apps.branch_data.workforce_flow import scope_queryset


class ProtectedProductError(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "protected_product"


def protected_reference_summary(exc):
    objects = getattr(exc, "protected_objects", getattr(exc, "restricted_objects", ()))
    counts = Counter(str(obj._meta.verbose_name_plural) for obj in objects)
    return ", ".join(f"{label}: {count}" for label, count in sorted(counts.items()))


class RecoveryRecordViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = RecoveryRecordSerializer
    search_fields = [
        "record_name",
        "reference",
        "module",
        "model_name",
        "deletion_reason",
        "deleted_by__full_name",
        "deleted_by__email",
    ]
    filterset_fields = ["module", "branch", "status"]
    ordering_fields = ["deleted_at", "expires_at", "record_name", "module"]
    ordering = ["-deleted_at"]
    permission_map = {
        "list": "settings.recovery.view",
        "retrieve": "settings.recovery.view",
        "summary": "settings.recovery.view",
        "activity": "settings.recovery.view",
        "export": "settings.recovery.export",
        "restore": "settings.recovery.restore",
        "bulk_restore": "settings.recovery.restore",
        "permanent_delete": "settings.recovery.permanent_delete",
        "permanent_archive": "settings.recovery.permanent_delete",
        "bulk_delete": "settings.recovery.permanent_delete",
    }

    def get_queryset(self):
        queryset = RecoveryRecord.objects.select_related(
            "deleted_by",
            "restored_by",
            "permanently_deleted_by",
            "branch",
            "content_type",
        )
        status_param = self.request.query_params.get("status")
        if not status_param:
            queryset = queryset.filter(status=RecoveryRecord.STATUS_DELETED)
        q = self.request.query_params.get("q", "").strip()
        if q:
            queryset = queryset.filter(
                Q(record_name__icontains=q)
                | Q(reference__icontains=q)
                | Q(module__icontains=q)
                | Q(deletion_reason__icontains=q)
                | Q(deleted_by__full_name__icontains=q)
                | Q(deleted_by__email__icontains=q)
            )
        return scope_queryset(self.request, queryset, "branch_id")

    def _get_object_instance(self, record):
        if not record.content_type:
            return None
        model_class = record.content_type.model_class()
        if model_class is None:
            return None
        alias = source_database_for_record(record)
        queryset = model_class._default_manager.using(alias).filter(pk=record.object_id)
        if alias.startswith("tenant_") and any(
            field.name == "branch" for field in model_class._meta.concrete_fields
        ):
            queryset = queryset.filter(branch_id=record.branch_id)
        return queryset.first()

    @staticmethod
    def _is_product(record):
        return record.module == "inventory" and record.model_name == "product"

    def _lock_record(self, record):
        return RecoveryRecord.objects.using("default").select_for_update().get(pk=record.pk)

    def _locked_product(self, record, instance):
        if instance is None or not instance.is_deleted:
            raise ValidationError({"detail": "The deleted product could not be verified in its source database. Refresh Recovery Centre or contact support."})
        if instance.branch_id != record.branch_id:
            raise ValidationError({"detail": "Product source branch does not match the recovery record."})
        from apps.inventory.models import Product
        product = Product.objects.using(instance._state.db).select_for_update().filter(
            pk=instance.pk, branch_id=record.branch_id, is_deleted=True
        ).first()
        if product is None:
            raise ValidationError({"detail": "The product recovery record has changed. Refresh and try again."})
        return product

    def _require_empty_stock(self, product):
        from apps.inventory.models import ProductStock
        stock = ProductStock.objects.using(product._state.db).filter(product_id=product.pk)
        if stock.filter(Q(current_stock__gt=0) | Q(reserved_stock__gt=0) | Q(damaged_stock__gt=0)).exists():
            raise ValidationError({"detail": "This product still has on-hand, reserved or damaged stock. Restore it and reconcile stock before archiving."})

    def _hard_delete_employee(self, employee):
        """
        Permanently remove an Employee and employee-owned related records.

        Some HRMS relations intentionally use PROTECT for normal operations.
        Permanent deletion from Recovery Centre is an explicit destructive
        action, so those employee-owned rows are removed first.
        """
        from apps.hrms.models import Employee, PayrollEntry
        from apps.hrms.payroll_visibility import refresh_runs_after_permanent_delete
        if employee._state.db != "default":
            raise ValidationError({"detail": "Employee recovery requires the central HRMS database."})
        employee = Employee.objects.using("default").select_for_update().get(pk=employee.pk)
        run_ids = list(PayrollEntry.objects.using("default").filter(
            employee_id=employee.pk,
        ).exclude(payroll_run_id=None).values_list("payroll_run_id", flat=True).distinct())

        # Delete direct loan repayments before their protected parent loans.
        for related_name in [
            "loan_repayments",
            "documents",
            "attendance_records",
            "leave_balances",
            "leave_requests",
            "salary_revisions",
            "salary_advances",
            "payroll_entries",
            "salary_certificates",
            "employee_letters",
            "vehicle_trips",
            "service_jobs",
        ]:
            manager = getattr(employee, related_name, None)
            if manager is not None:
                manager.all().delete()

        # EmployeeLoanRepayment also references EmployeeLoan with PROTECT, so
        # employee loans must be removed after repayments.
        loans = getattr(employee, "employee_loans", None)
        if loans is not None:
            for loan in list(loans.all()):
                repayments = getattr(loan, "repayments", None)
                if repayments is not None:
                    repayments.all().delete()
                loan.delete()

        # The linked User has SET_NULL to Employee, so keep the account row but
        # remove its employee link during Employee deletion. It remains inactive.
        linked_user = getattr(employee, "user", None)
        if linked_user is not None and linked_user.is_active:
            linked_user.is_active = False
            linked_user.save(using="default", update_fields=["is_active"])

        employee.delete()
        refresh_runs_after_permanent_delete(run_ids)

    def _restore_record(self, record, user):
        record = self._lock_record(record)
        if record.status != RecoveryRecord.STATUS_DELETED:
            raise ValidationError({"detail": "Only deleted records can be restored."})
        instance = self._get_object_instance(record)
        if instance is None:
            raise ValidationError(
                {"detail": "The original database record no longer exists."}
            )
        if self._is_product(record):
            # Lock and validate in the original tenant, never in the active
            # request's database. The index is the final concurrent-write guard.
            from apps.inventory.models import Product
            alias = instance._state.db
            try:
                with transaction.atomic(using=alias):
                    instance = self._locked_product(record, instance)
                    live = Product.objects.using(alias).filter(
                        branch_id=instance.branch_id, is_deleted=False,
                    ).exclude(pk=instance.pk)
                    if live.filter(sku__iexact=instance.sku).exists():
                        raise ValidationError({"detail": "Cannot restore: this SKU is already used by another product in this branch."})
                    if instance.barcode and live.filter(barcode=instance.barcode).exists():
                        raise ValidationError({"detail": "Cannot restore: this barcode is already used by another product in this branch."})
                    instance.is_deleted = False
                    instance.deleted_at = None
                    instance.deleted_by = None
                    instance.save(using=alias, update_fields=[
                        "is_deleted", "deleted_at", "deleted_by", "updated_at"
                    ])
            except IntegrityError as exc:
                constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", "")
                if constraint in {
                    "unique_product_sku_per_branch", "unique_product_barcode_per_branch",
                    "unique_unassigned_product_sku",
                }:
                    raise ValidationError({"detail": "Cannot restore: another product now uses this SKU or barcode."}) from exc
                raise
        elif hasattr(instance, "is_deleted"):
            instance.is_deleted = False
            update_fields = ["is_deleted"]
            if hasattr(instance, "deleted_at"):
                instance.deleted_at = None
                update_fields.append("deleted_at")
            if hasattr(instance, "deleted_by"):
                instance.deleted_by = None
                update_fields.append("deleted_by")
            if hasattr(instance, "updated_at"):
                update_fields.append("updated_at")
            instance.save(using=instance._state.db, update_fields=update_fields)
        elif record.module == "hrms" and record.model_name == "employee":
            from apps.hrms.models import Employee
            if instance._state.db != "default":
                raise ValidationError({"detail": "Employee recovery requires the central HRMS database."})
            instance = Employee.objects.using("default").select_for_update().get(pk=instance.pk)
            record.refresh_from_db(using="default")
            if record.status != RecoveryRecord.STATUS_DELETED:
                raise ValidationError({"detail": "Only deleted records can be restored."})
            # Employee was never modified when moved to Recovery Centre, so
            # preserve its original is_active/employment_status values.
            linked_user = getattr(instance, "user", None)
            if linked_user and not linked_user.is_active:
                linked_user.is_active = True
                linked_user.save(using="default", update_fields=["is_active"])
        else:
            raise ValidationError(
                {"detail": "This record type does not support recovery."}
            )

        if record.module == "hrms" and record.model_name == "employee":
            from apps.audit_logs.record_history import schedule_event
            schedule_event(instance, instance._state.db or "default", "RESTORED", commit_using=record._state.db or "default")
            from apps.hrms.payroll_visibility import record_payroll_visibility
            record_payroll_visibility(instance, "RESTORED")

        record.status = RecoveryRecord.STATUS_RESTORED
        record.restored_at = timezone.now()
        record.restored_by = user
        record.save(
            using="default",
            update_fields=["status", "restored_at", "restored_by", "updated_at"]
        )

        AuditLog.objects.create(
            user=user,
            branch=record.branch,
            module="recovery",
            action="restore",
            description=f"{record.reference or record.record_name} restored from Recovery Centre.",
            object_type=f"{record.module}.{record.model_name}",
            object_id=record.object_id,
            after_values=record.snapshot,
        )
        return record

    def _permanent_delete_record(self, record, user):
        record = self._lock_record(record)
        if record.status != RecoveryRecord.STATUS_DELETED:
            raise ValidationError(
                {"detail": "Only deleted records can be permanently deleted."}
            )
        instance = self._get_object_instance(record)
        if self._is_product(record):
            if instance is None:
                raise ValidationError({"detail": "The deleted product could not be verified in its source database. Contact support before permanent removal."})
            alias = instance._state.db
            try:
                with transaction.atomic(using=alias):
                    product = self._locked_product(record, instance)
                    # Explicit permanent deletion removes owned stock, rack
                    # allocations, variants and movement/adjustment history.
                    # Commercial references are still protected. Collect first
                    # so no related rows are deleted on a protected product.
                    Collector(using=alias).collect([product])
                    product.delete(using=alias)
            except (ProtectedError, RestrictedError) as exc:
                raise ProtectedProductError(
                    "Permanent deletion is blocked by: " + protected_reference_summary(exc)
                    + ". You can permanently archive the product if its stock is zero; transaction history will be retained and the SKU/barcode can be reused."
                ) from exc
        elif instance is not None:
            try:
                if record.module == "hrms" and record.model_name == "employee":
                    from apps.hrms.models import Employee
                    if instance._state.db != "default":
                        raise ValidationError({"detail": "Employee recovery requires the central HRMS database."})
                    instance = Employee.objects.using("default").select_for_update().filter(pk=instance.pk).first()
                    record.refresh_from_db(using="default")
                    if record.status != RecoveryRecord.STATUS_DELETED or instance is None:
                        raise ValidationError({"detail": "This employee recovery record has changed. Refresh Recovery Centre before trying again."})
                    self._hard_delete_employee(instance)
                else:
                    instance.delete(using=instance._state.db)
            except ProtectedError as exc:
                raise ValidationError(
                    {
                        "detail": (
                            "Permanent deletion is blocked by: " + protected_reference_summary(exc) + "."
                        )
                    }
                ) from exc

        record.status = RecoveryRecord.STATUS_PERMANENT
        record.permanently_deleted_at = timezone.now()
        record.permanently_deleted_by = user
        record.save(
            using="default",
            update_fields=[
                "status",
                "permanently_deleted_at",
                "permanently_deleted_by",
                "updated_at",
            ]
        )
        AuditLog.objects.create(
            user=user,
            branch=record.branch,
            module="recovery",
            action="permanent_delete",
            description=f"{record.reference or record.record_name} permanently deleted from Recovery Centre.",
            object_type=f"{record.module}.{record.model_name}",
            object_id=record.object_id,
            before_values=record.snapshot,
        )
        return record

    @action(detail=True, methods=["post"], url_path="permanent-archive")
    @transaction.atomic
    def permanent_archive(self, request, pk=None):
        """Explicit, non-restorable archive; retain original product and history."""
        record = self._lock_record(self.get_object())
        if not self._is_product(record) or record.status != RecoveryRecord.STATUS_DELETED:
            raise ValidationError({"detail": "Only deleted products can be permanently archived."})
        if request.data.get("confirm") is not True:
            raise ValidationError({"detail": "Confirm permanent archiving before continuing."})
        instance = self._get_object_instance(record)
        if instance is None:
            raise ValidationError({"detail": "The deleted product could not be verified in its source database."})
        alias = instance._state.db
        with transaction.atomic(using=alias):
            product = self._locked_product(record, instance)
            try:
                Collector(using=alias).collect([product])
            except (ProtectedError, RestrictedError):
                pass
            else:
                raise ValidationError({"detail": "No protected references remain. Use permanent deletion instead."})
            self._require_empty_stock(product)
            # Keep the soft-deleted product unchanged, including its SKU,
            # primary key and references. Partial indexes allow reuse by
            # a new product without altering any ledger/history rows.
            record.status = RecoveryRecord.STATUS_ARCHIVED
            record.permanently_deleted_at = timezone.now()
            record.permanently_deleted_by = request.user
            record.save(using="default", update_fields=[
                "status", "permanently_deleted_at", "permanently_deleted_by", "updated_at"
            ])
            AuditLog.objects.create(
                user=request.user, branch=record.branch, module="recovery",
                action="permanent_archive",
                description=f"{record.reference or record.record_name} permanently archived; referenced product and transaction history retained.",
                object_type=f"{record.module}.{record.model_name}",
                object_id=record.object_id, before_values=record.snapshot,
            )
        return Response(self.get_serializer(record).data)

    @action(detail=False, methods=["get"])
    def summary(self, request):
        now = timezone.now()
        current = scope_queryset(self.request, RecoveryRecord.objects.filter(status=RecoveryRecord.STATUS_DELETED), "branch_id")
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        restored = scope_queryset(self.request, RecoveryRecord.objects.filter(status=RecoveryRecord.STATUS_RESTORED), "branch_id")
        permanent = scope_queryset(self.request, RecoveryRecord.objects.filter(status=RecoveryRecord.STATUS_PERMANENT), "branch_id")
        return Response(
            {
                "total_deleted": current.count(),
                "deleted_today": current.filter(deleted_at__date=timezone.localdate()).count(),
                "restored_this_month": restored.filter(restored_at__gte=month_start).count(),
                "expiring_soon": current.filter(
                    expires_at__isnull=False,
                    expires_at__lte=now + timedelta(days=7),
                    expires_at__gte=now,
                ).count(),
                "permanent_deletes": permanent.count(),
            }
        )

    @action(detail=False, methods=["get"])
    def activity(self, request):
        queryset = RecoveryRecord.objects.exclude(status=RecoveryRecord.STATUS_DELETED).select_related(
            "deleted_by", "restored_by", "permanently_deleted_by", "branch"
        )
        queryset = scope_queryset(self.request, queryset, "branch_id")[:100]
        return Response(self.get_serializer(queryset, many=True).data)

    @action(detail=False, methods=["get"])
    def export(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = (
            'attachment; filename="recovery-centre-log.csv"'
        )
        writer = csv.writer(response)
        writer.writerow(
            [
                "Record",
                "Module",
                "Reference",
                "Branch",
                "Deleted By",
                "Deleted At",
                "Reason",
                "Expires At",
            ]
        )
        for record in queryset:
            writer.writerow(
                [
                    record.record_name,
                    record.module,
                    record.reference,
                    record.branch.branch_name if record.branch else "",
                    record.deleted_by.full_name if record.deleted_by else "System",
                    record.deleted_at.isoformat() if record.deleted_at else "",
                    record.deletion_reason,
                    record.expires_at.isoformat() if record.expires_at else "",
                ]
            )
        return response

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def restore(self, request, pk=None):
        record = self.get_object()
        record = self._restore_record(record, request.user)
        return Response(self.get_serializer(record).data)

    @action(detail=True, methods=["delete"], url_path="permanent-delete")
    @transaction.atomic
    def permanent_delete(self, request, pk=None):
        record = self.get_object()
        self._permanent_delete_record(record, request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["post"], url_path="bulk-restore")
    @transaction.atomic
    def bulk_restore(self, request):
        ids = request.data.get("ids") or []
        if not ids:
            raise ValidationError({"ids": "Select at least one recovery record."})
        records = list(scope_queryset(self.request, RecoveryRecord.objects.filter(pk__in=ids), "branch_id"))
        for record in records:
            self._restore_record(record, request.user)
        return Response({"restored": len(records)})

    @action(detail=False, methods=["post"], url_path="bulk-delete")
    @transaction.atomic
    def bulk_delete(self, request):
        ids = request.data.get("ids") or []
        if not ids:
            raise ValidationError({"ids": "Select at least one recovery record."})
        records = list(scope_queryset(self.request, RecoveryRecord.objects.filter(pk__in=ids), "branch_id"))
        for record in records:
            self._permanent_delete_record(record, request.user)
        return Response({"deleted": len(records)})


class RecoverySettingsViewSet(viewsets.ViewSet):
    permission_map = {
        "current": "settings.recovery.view",
    }

    @action(detail=False, methods=["get", "patch"], url_path="current")
    def current(self, request):
        obj = RecoverySettings.current()
        if request.method == "PATCH":
            if not (
                request.user.is_superuser
                or (request.user.role and request.user.role.code == "ADMIN")
                or request.user.has_operation_permission("settings.recovery.edit")
            ):
                return Response(
                    {
                        "detail": "You do not have permission to change recovery settings."
                    },
                    status=status.HTTP_403_FORBIDDEN,
                )
            serializer = RecoverySettingsSerializer(
                obj,
                data=request.data,
                partial=True,
            )
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return Response(serializer.data)
        return Response(RecoverySettingsSerializer(obj).data)
