"""Deliver activity notifications outside the business request transaction."""
import logging
from celery import shared_task
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import transaction, OperationalError, InterfaceError
from django.utils import timezone
from .models import ActivityNotificationOutbox, Notification

logger = logging.getLogger(__name__)
ACTIVITY_TYPE = 'RECORD_ACTIVITY'
RELATED_MODEL = 'audit_logs.auditlog'
VERBS = {'CREATED': 'added', 'UPDATED': 'updated', 'DELETED': 'deleted', 'RESTORED': 'restored'}


def eligible(label, actor_id, action):
    return bool(actor_id and action in VERBS and label.split('.')[0] not in {'notifications', 'audit_logs'})


def enqueue_activity(outbox_id):
    # Redis failure must not lose the committed outbox row or fail the request.
    try:
        deliver_activity.apply_async(args=[outbox_id], retry=False)
    except Exception:
        logger.exception('Activity notification enqueue failed; beat will retry outbox %s', outbox_id)


@shared_task(autoretry_for=(OperationalError, InterfaceError), retry_backoff=True, retry_kwargs={'max_retries': 5}, ignore_result=True)
def deliver_activity(outbox_id):
    with transaction.atomic(using='default'):
        item = ActivityNotificationOutbox.objects.using('default').select_for_update().filter(pk=outbox_id).first()
        if item is None or item.delivered_at is not None:
            return
        event = item.event
        meta = event.after_values or {}
        actor_id = meta.get('actor_id')
        if event.module == 'model_history' and eligible(event.object_type, actor_id, event.action):
            recipients = get_user_model().objects.using('default').filter(is_active=True, is_superuser=True).exclude(pk=actor_id)
            try:
                label = str(apps.get_model(event.object_type)._meta.verbose_name).title()
            except (LookupError, ValueError):
                label = event.object_type
            verb = VERBS[event.action]
            branch = event.branch.branch_name if event.branch_id else 'Shared / unassigned'
            actor = meta.get('actor_name') or 'Employee'
            record = meta.get('record_id') or '?'
            Notification.objects.using('default').bulk_create([
                Notification(user_id=uid, branch_id=event.branch_id, notification_type=ACTIVITY_TYPE,
                             title=f'{label} {verb}'[:250],
                             message=f'{actor} {verb} {label} #{record}. Branch: {branch}.',
                             priority='WARNING' if event.action == 'DELETED' else 'INFO',
                             related_model=RELATED_MODEL, related_object_id=str(event.pk))
                for uid in recipients.values_list('pk', flat=True)
            ])
        # Row lock + same transaction makes repeated delivery safe even after a worker crash.
        item.delivered_at = timezone.now()
        item.save(using='default', update_fields=['delivered_at'])


@shared_task(ignore_result=True)
def retry_pending_activity():
    ids = list(ActivityNotificationOutbox.objects.using('default').filter(delivered_at__isnull=True).order_by('pk').values_list('pk', flat=True)[:200])
    for pk in ids:
        enqueue_activity(pk)
