"""Audit adapters for ORM operations that bypass Django save signals.

The original ORM operations and return values are preserved. These adapters
are opt-in at application call sites, not global ORM monkey patches.
"""
from django.db import transaction
from .record_history import schedule_event, tracked


def _write_queryset(manager_or_queryset):
    qs = manager_or_queryset.all()
    qs._for_write = True
    return qs


def audited_update(manager_or_queryset, **values):
    qs = _write_queryset(manager_or_queryset)
    if not tracked(qs.model):
        return qs.update(**values)
    alias = qs.db
    with transaction.atomic(using=alias):
        rows = list(qs.select_for_update(of=('self',)))
        count = qs.update(**values)
        if count:
            for row in rows:
                action = 'UPDATED'
                if values.get('is_deleted') is True and getattr(row, 'is_deleted', None) is False:
                    action = 'DELETED'
                elif values.get('is_deleted') is False and getattr(row, 'is_deleted', None) is True:
                    action = 'RESTORED'
                schedule_event(row, alias, action, values.keys())
        return count


def audited_bulk_create(manager_or_queryset, objects, *args, **kwargs):
    qs = _write_queryset(manager_or_queryset)
    alias = qs.db
    with transaction.atomic(using=alias):
        result = qs.bulk_create(objects, *args, **kwargs)
        if tracked(qs.model) and not kwargs.get('ignore_conflicts') and not kwargs.get('update_conflicts'):
            for row in result:
                schedule_event(row, alias, 'CREATED')
        return result


def audited_bulk_update(manager_or_queryset, objects, fields, *args, **kwargs):
    qs = _write_queryset(manager_or_queryset)
    alias = qs.db
    objects = list(objects)
    with transaction.atomic(using=alias):
        if tracked(qs.model):
            pks = {row.pk for row in objects if row.pk is not None}
            existing = list(qs.filter(pk__in=pks).select_for_update(of=('self',)))
        else:
            existing = []
        count = qs.bulk_update(objects, fields, *args, **kwargs)
        if count:
            for row in existing:
                schedule_event(row, alias, 'UPDATED', fields)
        return count
