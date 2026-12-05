from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import Role
from apps.audit_logs.models import AuditLog
from apps.audit_logs.record_history import request_context
from apps.branches.models import Branch
from apps.notifications.models import ActivityNotificationOutbox, Notification
from apps.notifications.navigation import target_for
from apps.notifications.tasks import ACTIVITY_TYPE, eligible, deliver_activity, retry_pending_activity
from apps.notifications.views import NotificationViewSet


class ActivityNotificationUnitTests(SimpleTestCase):
    def test_eligible_changes_and_exclusions(self):
        for action in ('CREATED', 'UPDATED', 'DELETED', 'RESTORED'):
            self.assertTrue(eligible('inventory.product', 8, action))
        self.assertFalse(eligible('inventory.product', None, 'UPDATED'))
        self.assertFalse(eligible('notifications.notification', 8, 'UPDATED'))
        self.assertFalse(eligible('audit_logs.auditlog', 8, 'UPDATED'))
        self.assertFalse(eligible('inventory.product', 8, 'READ'))

    def test_deleted_target_has_exact_storage_identity(self):
        target = target_for(SimpleNamespace(object_type='inventory.product', action='DELETED', after_values={
            'record_id': '18', 'source_db': 'tenant_non_vat_2', 'branch_id': 2,
        }))
        parts = urlsplit(target['path'])
        self.assertEqual(parts.path, '/record-history')
        self.assertEqual(parse_qs(parts.query), {'model': ['inventory.product'], 'record_id': ['18'], 'source_db': ['tenant_non_vat_2'], 'branch': ['2']})
        self.assertIsNone(target['branch_id'])


class ActivityNotificationDatabaseTests(TestCase):
    databases = {'default'}

    def setUp(self):
        User = get_user_model()
        self.actor = User.objects.using('default').create(username='activity_actor', email='actor@example.invalid', full_name='Test Employee')
        self.admin = User.objects.using('default').create(username='activity_admin', email='admin@example.invalid', is_superuser=True)
        self.admin2 = User.objects.using('default').create(username='activity_admin2', email='admin2@example.invalid', is_superuser=True)
        self.inactive = User.objects.using('default').create(username='activity_inactive', email='inactive@example.invalid', is_superuser=True, is_active=False)
        self.branch = Branch.objects.using('default').create(branch_code='ACT_TEST', branch_name='Activity branch', tax_mode='VAT')
        self.factory = APIRequestFactory()
        patcher = patch('apps.notifications.tasks.enqueue_activity')
        self.enqueue = patcher.start()
        self.addCleanup(patcher.stop)

    def event(self, actor=None, action='UPDATED', model='branches.branch', source='default', record_id=None):
        actor = actor or self.actor
        event = AuditLog.objects.using('default').create(user=actor, branch=self.branch, module='model_history', action=action,
            object_type=model, object_id=f'{source}:{record_id or self.branch.pk}', description='Test activity',
            after_values={'actor_id': actor.pk, 'actor_name': 'Test Employee', 'record_id': str(record_id or self.branch.pk), 'source_db': source, 'branch_id': self.branch.pk})
        return ActivityNotificationOutbox.objects.using('default').create(event=event)

    def test_committed_history_queues_and_rollback_does_not(self):
        token = request_context.set(SimpleNamespace(user=self.actor))
        try:
            with self.captureOnCommitCallbacks(using='default', execute=True):
                role = Role.objects.using('default').create(name='Activity test role', code='ACT_TEST')
            outbox = ActivityNotificationOutbox.objects.using('default').get(event__object_type='accounts.role', event__object_id=f'default:{role.pk}')
            self.enqueue.assert_called_with(outbox.pk)
            with self.captureOnCommitCallbacks(using='default', execute=True):
                try:
                    with transaction.atomic(using='default'):
                        rolled_back = Role.objects.using('default').create(name='Activity rollback role', code='ACT_ROLLBACK')
                        raise RuntimeError('rollback')
                except RuntimeError:
                    pass
            self.assertFalse(ActivityNotificationOutbox.objects.using('default').filter(event__object_type='accounts.role', event__object_id=f'default:{rolled_back.pk}').exists())
        finally:
            request_context.reset(token)

    def test_delivery_only_active_superadmins_and_idempotent(self):
        item = self.event()
        deliver_activity.run(item.pk)
        deliver_activity.run(item.pk)
        notifications = Notification.objects.using('default').filter(notification_type=ACTIVITY_TYPE)
        self.assertCountEqual(notifications.values_list('user_id', flat=True), [self.admin.pk, self.admin2.pk])
        self.assertIn('Test Employee', notifications.first().message)
        item.refresh_from_db(using='default')
        self.assertIsNotNone(item.delivered_at)

    def test_superadmin_actor_does_not_notify_self(self):
        item = self.event(actor=self.admin)
        deliver_activity.run(item.pk)
        self.assertEqual(list(Notification.objects.using('default').filter(notification_type=ACTIVITY_TYPE).values_list('user_id', flat=True)), [self.admin2.pk])

    def test_pending_outbox_recovery(self):
        pending = self.event()
        delivered = self.event()
        deliver_activity.run(delivered.pk)
        self.enqueue.reset_mock()
        retry_pending_activity.run()
        self.enqueue.assert_called_once_with(pending.pk)

    def test_notification_ownership_and_open(self):
        item = self.event()
        deliver_activity.run(item.pk)
        notification = Notification.objects.using('default').get(user=self.admin, related_object_id=str(item.event_id))
        path = f'/api/notifications/{notification.pk}/open/'
        view = NotificationViewSet.as_view({'post': 'open_notification'})
        request = self.factory.post(path)
        force_authenticate(request, user=self.admin2)
        self.assertEqual(view(request, pk=notification.pk).status_code, 404)
        request = self.factory.post(path)
        force_authenticate(request, user=self.admin)
        response = view(request, pk=notification.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['target']['path'], f'/branches/{self.branch.pk}')
        notification.refresh_from_db(using='default')
        self.assertTrue(notification.is_read)

    def test_demoted_admin_cannot_read_activity(self):
        item = self.event()
        deliver_activity.run(item.pk)
        notification = Notification.objects.using('default').get(user=self.admin, related_object_id=str(item.event_id))
        self.admin.is_superuser = False
        self.admin.permissions = ['notifications.notifications.view']
        self.admin.save(using='default', update_fields=['is_superuser', 'permissions'])
        request = self.factory.get(f'/api/notifications/{notification.pk}/')
        force_authenticate(request, user=self.admin)
        response = NotificationViewSet.as_view({'get': 'retrieve'})(request, pk=notification.pk)
        self.assertEqual(response.status_code, 404)

    def test_unread_count_not_limited_by_pagination(self):
        Notification.objects.using('default').bulk_create([
            Notification(user=self.admin, notification_type='TEST', title='Test', message='Test') for _ in range(25)
        ])
        request = self.factory.get('/api/notifications/unread-count/')
        force_authenticate(request, user=self.admin)
        response = NotificationViewSet.as_view({'get': 'unread_count'})(request)
        self.assertEqual(response.data['data']['count'], 25)
