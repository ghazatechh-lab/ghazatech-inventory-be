from types import SimpleNamespace
from unittest.mock import Mock, patch
from django.test import SimpleTestCase
from apps.audit_logs.history_api import RecordHistoryPermission, scope_history, event_data
from apps.audit_logs.record_history import record_branch, tracked
from apps.inventory.models import Product
from apps.audit_logs.models import AuditLog


class RecordHistoryTests(SimpleTestCase):
    def user(self, grants=(), branch=2, admin=False):
        return SimpleNamespace(is_authenticated=True, is_superuser=admin, role=None,
                               branch_id=branch, has_operation_permission=lambda code: code in grants)

    def test_permission_denied_without_grant(self):
        self.assertFalse(RecordHistoryPermission().has_permission(SimpleNamespace(user=self.user()), None))

    def test_permission_granted(self):
        self.assertTrue(RecordHistoryPermission().has_permission(SimpleNamespace(user=self.user(['settings.record_history.view'])), None))

    def test_super_admin(self):
        self.assertTrue(RecordHistoryPermission().has_permission(SimpleNamespace(user=self.user(admin=True)), None))

    def test_tenant_identity_precedes_record_branch(self):
        self.assertEqual(record_branch(Product(pk=7, branch_id=1), 'tenant_non_vat_2'), 2)

    def test_branch_filter_for_restricted_user(self):
        qs = Mock()
        scope_history(qs, self.user())
        qs.filter.assert_called_once_with(after_values__access_branch_ids__contains=[2])

    def test_global_scope_denied_for_restricted_user(self):
        qs = Mock()
        self.assertIs(scope_history(qs, self.user(), 'global'), qs.none.return_value)

    def test_audit_logs_not_recursively_tracked(self):
        self.assertFalse(tracked(AuditLog))
        self.assertTrue(tracked(Product))

    def test_actor_snapshot_preserved(self):
        event = SimpleNamespace(pk=1, object_type='inventory.product', action='DELETED', branch_id=None,
            after_values={'actor_name':'Original employee', 'occurred_at':'2026-12-05T09:00:00Z', 'record_id':'7'})
        self.assertEqual(event_data(event)['actor_name'], 'Original employee')
        self.assertEqual(event_data(event)['occurred_at'], '2026-12-05T09:00:00Z')


from django.db import transaction
from django.test import TestCase
from django.contrib.auth import get_user_model
from apps.accounts.models import Role
from apps.audit_logs.record_history import request_context
from apps.audit_logs.bulk_history import audited_update, audited_bulk_create, audited_bulk_update


class RecordHistoryDatabaseTests(TestCase):
    databases = {'default'}

    def setUp(self):
        super().setUp()
        patcher = patch('apps.notifications.tasks.enqueue_activity')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_model_save_delete_and_actor_snapshot(self):
        user = get_user_model().objects.using('default').create(username='history-test', email='history-test@example.invalid', full_name='History Tester')
        token = request_context.set(SimpleNamespace(user=user))
        try:
            with self.captureOnCommitCallbacks(using='default', execute=True):
                role = Role.objects.using('default').create(name='History role', code='HISTORY_TEST')
                pk = role.pk
                role.description = 'Changed'
                role.save(using='default', update_fields=['description'])
                role.delete(using='default')
        finally:
            request_context.reset(token)
        rows = list(AuditLog.objects.using('default').filter(module='model_history', object_type='accounts.role', object_id=f'default:{pk}').order_by('pk'))
        self.assertEqual([row.action for row in rows], ['CREATED', 'UPDATED', 'DELETED'])
        self.assertTrue(all(row.after_values['actor_name'] == 'History Tester' for row in rows))

    def test_rollback_does_not_generate_history(self):
        with self.captureOnCommitCallbacks(using='default', execute=True):
            try:
                with transaction.atomic(using='default'):
                    role = Role.objects.using('default').create(name='Rollback role', code='ROLLBACK_TEST')
                    pk = role.pk
                    raise RuntimeError('rollback')
            except RuntimeError:
                pass
        self.assertFalse(AuditLog.objects.using('default').filter(module='model_history', object_type='accounts.role', object_id=f'default:{pk}').exists())

    def test_bulk_operations_generate_events(self):
        with self.captureOnCommitCallbacks(using='default', execute=True):
            role = audited_bulk_create(Role.objects.using('default'), [Role(name='Bulk role', code='BULK_TEST')])[0]
            audited_update(Role.objects.using('default').filter(pk=role.pk), description='One')
            role.description = 'Two'
            audited_bulk_update(Role.objects.using('default'), [role], ['description'])
        actions = list(AuditLog.objects.using('default').filter(module='model_history', object_type='accounts.role', object_id=f'default:{role.pk}').order_by('pk').values_list('action', flat=True))
        self.assertEqual(actions, ['CREATED', 'UPDATED', 'UPDATED'])
