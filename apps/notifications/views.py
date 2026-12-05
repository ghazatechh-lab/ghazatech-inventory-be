import logging
from rest_framework.viewsets import ReadOnlyModelViewSet
from rest_framework.decorators import action
from apps.common.response import ok
from apps.audit_logs.models import AuditLog
from apps.audit_logs.bulk_history import audited_update
from .models import Notification
from .serializers import NotificationSerializer
from .tasks import ACTIVITY_TYPE, RELATED_MODEL
from .navigation import target_for, history_target

logger = logging.getLogger(__name__)


class NotificationViewSet(ReadOnlyModelViewSet):
    serializer_class = NotificationSerializer
    # Keep the existing project-wide permission checks; restrict every query
    # to its owner and activity alerts to active superusers.
    filter_backends = []

    def get_queryset(self):
        qs = Notification.objects.using('default').filter(user_id=self.request.user.pk)
        if not (self.request.user.is_superuser and self.request.user.is_active):
            qs = qs.exclude(notification_type=ACTIVITY_TYPE)
        return qs.order_by('-created_at', '-pk')

    @action(detail=False, methods=['get'], url_path='unread-count')
    def unread_count(self, request):
        return ok({'count': self.get_queryset().filter(is_read=False).count()})

    @action(detail=True, methods=['post'], url_path='mark-read')
    def mark_read(self, request, pk=None):
        obj = self.get_object()
        audited_update(self.get_queryset().filter(pk=obj.pk, is_read=False), is_read=True)
        obj.is_read = True
        return ok(NotificationSerializer(obj).data)

    @action(detail=False, methods=['post'], url_path='mark-all-read')
    def mark_all_read(self, request):
        audited_update(self.get_queryset().filter(is_read=False), is_read=True)
        return ok(message='Notifications marked read')

    @action(detail=True, methods=['post'], url_path='open')
    def open_notification(self, request, pk=None):
        obj = self.get_object()
        target = None
        if request.user.is_superuser and obj.notification_type == ACTIVITY_TYPE and obj.related_model == RELATED_MODEL:
            event = AuditLog.objects.using('default').filter(pk=obj.related_object_id, module='model_history').first() if obj.related_object_id.isdecimal() else None
            if event:
                try:
                    target = target_for(event)
                except Exception:
                    logger.exception('Notification target resolution failed for event %s', event.pk)
                    target = history_target(event)
        audited_update(self.get_queryset().filter(pk=obj.pk, is_read=False), is_read=True)
        return ok({'target': target})
