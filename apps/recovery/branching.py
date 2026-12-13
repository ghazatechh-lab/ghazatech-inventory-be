import re

from rest_framework.exceptions import ValidationError

from apps.branch_data.services import database_alias_for_branch
from apps.branch_data.schema_routing import register_branch_connection
from apps.branches.models import Branch

PHYSICAL_CODES = {"BR01", "BR02"}
TRANSACTION_APPS = {"sales", "purchases", "customers", "suppliers", "finance", "shipments"}
PHYSICAL_INVENTORY_MODELS = {"productstock", "stockmovement", "stockadjustment"}
TENANT_ALIAS = re.compile(r"tenant_(vat|non_vat)_([1-9][0-9]*)")


def source_database_for_record(record):
    snapshot = record.snapshot or {}
    explicit = snapshot.get("__recovery_source_db")
    if explicit in {"default", "vat", "non_vat"}:
        return explicit
    if explicit:
        match = TENANT_ALIAS.fullmatch(str(explicit))
        if not match:
            raise ValidationError({"detail": "Unrecognized recovery source database."})
        base, branch_id = match.groups()
        branch_id = int(branch_id)
        if record.branch_id != branch_id:
            raise ValidationError({"detail": "Recovery source branch does not match the recorded branch."})
        branch = Branch.objects.using("default").filter(pk=branch_id).first()
        expected = "VAT" if base == "vat" else "NON_VAT"
        if branch is None or branch.tax_mode != expected:
            raise ValidationError({"detail": "Recovery source branch or tax classification has changed."})
        return register_branch_connection(branch_id, expected)
    # Preserve existing routing for legacy records without source metadata.
    if not record.branch_id:
        return "default"
    if record.module in TRANSACTION_APPS or (
        record.module == "inventory" and record.model_name in PHYSICAL_INVENTORY_MODELS
    ):
        return database_alias_for_branch(record.branch_id)
    return "default"
