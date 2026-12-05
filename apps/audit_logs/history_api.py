"""Read-only history endpoint. Access and physical branch scoping are server-side."""
from django.db.models import Q
from rest_framework.permissions import BasePermission
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.branch_access import get_user_branch_id
from apps.common.pagination import StandardResultsSetPagination
from .history_identity import permitted
from .models import AuditLog
from .record_history import MODULE, tracked
from django.apps import apps


class RecordHistoryPermission(BasePermission):
    message = 'Record History permission is required.'

    def has_permission(self, request, view):
        return permitted(request.user)


def scope_history(queryset, user, branch=None):
    all_branches = permitted(user, 'branches.view_all')
    may_switch = permitted(user, 'branches.switch')
    if branch not in (None, '', 'global'):
        try:
            branch = int(branch)
            if branch <= 0:
                raise ValueError()
        except (TypeError, ValueError):
            raise ValidationError({'branch': 'Invalid branch.'})
    if all_branches:
        if branch == 'global':
            return queryset.filter(after_values__branch_id=None)
        return queryset.filter(after_values__branch_id=branch) if branch else queryset
    assigned = get_user_branch_id(user)
    if branch == 'global':
        return queryset.none()
    target = assigned
    if branch and may_switch:
        from apps.branches.models import Branch
        if not Branch.objects.using('default').filter(pk=branch, is_active=True).exists():
            return queryset.none()
        target = branch
    if not target:
        return queryset.none()
    qs = queryset.filter(after_values__access_branch_ids__contains=[int(target)])
    return qs.filter(after_values__branch_id=branch) if branch else qs


def event_data(event):
    if event is None:
        return None
    meta = event.after_values or {}
    return {'id': event.pk, 'model': event.object_type, 'record_id': meta.get('record_id'),
            'source_db': meta.get('source_db'), 'branch_id': meta.get('branch_id'),
            'branch_name': event.branch.branch_name if event.branch_id else None,
            'actor_id': meta.get('actor_id'), 'actor_name': meta.get('actor_name') or 'System / unidentified',
            'action': event.action, 'occurred_at': meta.get('occurred_at') or event.created_at.isoformat(),
            'changed_fields': meta.get('changed_fields', [])}


class RecordHistoryView(APIView):
    permission_classes = [RecordHistoryPermission]

    def get(self, request):
        params = request.query_params
        qs = scope_history(AuditLog.objects.using('default').filter(module=MODULE), request.user, params.get('history_branch'))
        qs = qs.select_related('branch').order_by('-created_at', '-pk')
        model = (params.get('model') or '').strip().lower()
        record_id = (params.get('record_id') or '').strip()
        storage = (params.get('source_db') or '').strip()
        if model:
            qs = qs.filter(object_type=model)
        if record_id:
            if not model:
                raise ValidationError({'model': 'A model is required with a record ID.'})
            qs = qs.filter(after_values__record_id=record_id)
        if storage:
            qs = qs.filter(after_values__source_db=storage)
        summary = None
        if record_id and params.get("summary") == "1":
            # Never merge overlapping IDs from different physical stores.
            identities = list(qs.order_by().values_list('object_id', flat=True).distinct()[:2])
            if len(identities) > 1:
                raise ValidationError({'source_db': 'Multiple storage identities match. Select a source branch/storage in Record History.'})
            summary = {'added': event_data(qs.filter(action='CREATED').order_by('created_at', 'pk').first()),
                       'updated': event_data(qs.filter(action='UPDATED').first()),
                       'deleted': event_data(qs.filter(action='DELETED').first())}
        action = (params.get('action') or '').strip().upper()
        if action:
            if action not in {'CREATED', 'UPDATED', 'DELETED', 'RESTORED'}:
                raise ValidationError({'action': 'Invalid history action.'})
            qs = qs.filter(action=action)
        search = (params.get('search') or '').strip()[:150]
        if search:
            qs = qs.filter(Q(object_type__icontains=search) | Q(after_values__actor_name__icontains=search) | Q(after_values__record_id__icontains=search))
        paginator = StandardResultsSetPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        response = paginator.get_paginated_response([event_data(event) for event in page])
        if summary is not None:
            response.data['summary'] = summary
        response.data['models'] = sorted(model._meta.label_lower for model in apps.get_models() if tracked(model))
        return response
