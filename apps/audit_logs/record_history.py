"""Central model activity history. Stores attribution, never business field values."""
import logging
import re
from contextvars import ContextVar

from django.apps import apps
from django.db import transaction
from django.db.models.signals import pre_save, post_save, pre_delete, post_delete, m2m_changed
from django.utils import timezone

from .actor_tracking import person_name, to_int

logger = logging.getLogger(__name__)
request_context = ContextVar("record_history_request", default=None)
MODULE = "model_history"
PERMISSION = "settings.record_history.view"
TENANT = re.compile(r"^tenant_(?:vat|non_vat)_(\d+)$")
BUSINESS_APPS = frozenset({
    "accounts", "branches", "inventory", "customers", "suppliers", "sales",
    "purchases", "hrms", "finance", "transfers", "shipments", "service_repairs",
    "fleet", "notifications", "reports", "recovery",
})


def tracked(sender):
    return (sender._meta.apps is apps and sender._meta.app_label in BUSINESS_APPS
            and sender._meta.label_lower != "notifications.activitynotificationoutbox"
            and not sender._meta.auto_created and not sender._meta.proxy)


OWNERSHIP_RELATIONS = ("employee", "transfer", "shipment", "service_job", "vehicle", "stock",
                       "payroll_run", "payroll_entry", "invoice", "order", "purchase_order",
                       "sales_order", "quotation", "grn", "bill", "supplier_bill", "payment",
                       "supplier_payment", "supplier_return", "vendor_credit", "expense",
                       "journal_entry", "journal", "product", "variant", "asset", "parent")


def record_branch(instance, using, depth=0):
    match = TENANT.fullmatch(using or "")
    if match:
        return int(match.group(1))
    if instance._meta.label_lower == "branches.branch":
        return to_int(instance.pk)
    # Direct or source ownership only. Never use a client-supplied branch header
    # to assign an otherwise global record to a branch.
    for field in ("branch_id", "source_branch_id", "from_branch_id"):
        value = to_int(instance.__dict__.get(field))
        if value is not None:
            return value
    if depth < 3:
        for name in OWNERSHIP_RELATIONS:
            parent_id = instance.__dict__.get(f"{name}_id")
            if parent_id is None:
                continue
            try:
                field = instance._meta.get_field(name)
                with transaction.atomic(using=using):
                    parent = field.related_model._base_manager.using(using).filter(pk=parent_id).first()
                if parent is not None:
                    branch = record_branch(parent, using, depth + 1)
                    if branch is not None:
                        return branch
            except Exception:
                # Unknown ownership must remain restricted, never guessed.
                logger.exception("Unable to resolve history ownership for %s", instance._meta.label_lower)
                break
    return None


def schedule_event(instance, using, action, changed_fields=None, *, commit_using=None):
    if not tracked(type(instance)) or instance.pk is None or (instance._meta.app_label in {"accounts", "branches"} and using != "default"):
        return
    from .models import AuditLog
    from apps.branches.models import Branch
    from django.contrib.auth import get_user_model

    request = request_context.get()
    actor = getattr(request, "user", None)
    actor_id = getattr(actor, "pk", None) if getattr(actor, "is_authenticated", False) else None
    actor_name = person_name(actor) if actor_id else "System / unidentified"
    branch_id = getattr(instance, "_history_delete_branch", None) if action == "DELETED" and hasattr(instance, "_history_delete_branch") else record_branch(instance, using)
    label = instance._meta.label_lower
    access_branches = [branch_id] if branch_id is not None else []
    # Both sender and recipient can inspect a transfer they can already access.
    if label == "transfers.stocktransfer":
        destination = to_int(instance.__dict__.get("to_branch_id"))
        if destination is not None and destination not in access_branches:
            access_branches.append(destination)
    pk = str(instance.pk)
    occurred_at = timezone.now().isoformat()
    # Snapshot only audit identity and field names; no passwords, tokens, salary
    # values, personal documents, request bodies or arbitrary model values.
    metadata = {"record_id": pk, "source_db": using, "branch_id": branch_id,
                "access_branch_ids": access_branches, "actor_id": actor_id, "actor_name": actor_name,
                "occurred_at": occurred_at, "changed_fields": sorted(changed_fields or [])}
    from apps.notifications.navigation import parent_identity
    parent = parent_identity(instance)
    if parent:
        metadata["navigation_parent"] = parent
    key = f"{using}:{pk}"

    def persist():
        try:
            user_id = actor_id if actor_id and get_user_model().objects.using("default").filter(pk=actor_id).exists() else None
            live_branch_id = branch_id if branch_id and Branch.objects.using("default").filter(pk=branch_id).exists() else None
            from apps.notifications.models import ActivityNotificationOutbox
            from apps.notifications.tasks import eligible, enqueue_activity
            with transaction.atomic(using="default"):
                event = AuditLog.objects.using("default").create(
                    user_id=user_id, branch_id=live_branch_id, module=MODULE,
                    action=action, object_type=label, object_id=key,
                    description=f"{action.title()} {label} #{pk}", after_values=metadata,
                )
                if eligible(label, actor_id, action):
                    pending = ActivityNotificationOutbox.objects.using("default").create(event=event)
                    transaction.on_commit(lambda: enqueue_activity(pending.pk), using="default")
        except Exception:
            # A central audit failure must not trigger a retry of an already
            # committed financial/stock transaction. Make the failure observable.
            logger.exception("Record history write failed: %s %s %s", label, key, action)

    transaction.on_commit(persist, using=commit_using or using)


def before_save(sender, instance, using, raw=False, update_fields=None, **kwargs):
    if raw or not tracked(sender):
        return
    instance._history_previous_deleted = None
    if instance.pk is not None and any(f.name == "is_deleted" for f in sender._meta.concrete_fields):
        if update_fields is None or "is_deleted" in update_fields:
            instance._history_previous_deleted = (sender._base_manager.using(using)
                .filter(pk=instance.pk).values_list("is_deleted", flat=True).first())


def after_save(sender, instance, created, using, raw=False, update_fields=None, **kwargs):
    if raw or not tracked(sender):
        return
    if not created and sender._meta.label_lower == "accounts.user" and update_fields and set(update_fields) == {"last_login"}:
        return
    old_deleted = getattr(instance, "_history_previous_deleted", None)
    new_deleted = getattr(instance, "is_deleted", None)
    if created:
        action = "CREATED"
    elif old_deleted is False and new_deleted is True:
        action = "DELETED"
    elif old_deleted is True and new_deleted is False:
        action = "RESTORED"
    else:
        action = "UPDATED"
    schedule_event(instance, using, action, update_fields)


def before_delete(sender, instance, using, **kwargs):
    if tracked(sender):
        instance._history_delete_branch = record_branch(instance, using)


def after_delete(sender, instance, using, **kwargs):
    if tracked(sender):
        schedule_event(instance, using, "DELETED")


def after_m2m(sender, instance, action, using, **kwargs):
    if action in {"post_add", "post_remove", "post_clear"} and tracked(type(instance)):
        if action != "post_clear" and not kwargs.get("pk_set"):
            return
        schedule_event(instance, using, "UPDATED", [sender._meta.model_name])


def connect_signals():
    for model in apps.get_models():
        if tracked(model):
            pre_save.connect(before_save, sender=model, dispatch_uid="record_history.before_save")
            post_save.connect(after_save, sender=model, dispatch_uid="record_history.after_save")
            pre_delete.connect(before_delete, sender=model, dispatch_uid="record_history.before_delete")
            post_delete.connect(after_delete, sender=model, dispatch_uid="record_history.after_delete")
    m2m_changed.connect(after_m2m, dispatch_uid="record_history.after_m2m")
