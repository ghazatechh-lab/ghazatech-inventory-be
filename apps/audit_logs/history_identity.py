"""Attach record identities only to recognized model list/detail responses."""
from .actor_tracking import rows_from_data, to_int
from .record_history import PERMISSION, tracked
from apps.common.permission_helpers import is_admin_user


def permitted(user, code=PERMISSION):
    return bool(getattr(user, 'is_authenticated', False) and (
        is_admin_user(user) or user.has_operation_permission(code)))


def row_branch(row, model, request):
    if model._meta.label_lower == 'branches.branch':
        return to_int(row.get('id'))
    for name in ('source_branch_id', 'source_branch', 'branch_id', 'branch', 'from_branch_id', 'from_branch'):
        value = to_int(row.get(name))
        if value is not None:
            return value
    # Inventory catalog references have no branch FK, but live in physical
    # branch schemas. Consolidated rows carry source_branch_id explicitly.
    if model._meta.label_lower in {'inventory.brand', 'inventory.category'}:
        from apps.branches.models import Branch
        value = to_int(request.query_params.get('source_branch_id') or request.query_params.get('branch') or request.headers.get('X-Branch-ID'))
        if value and Branch.objects.using('default').filter(pk=value, tax_mode__in=['VAT', 'NON_VAT']).exists():
            return value
    return None


def annotate_history_identity(request, response, view):
    if not permitted(request.user) or view is None:
        return
    action = getattr(view, 'action', '')
    queryset = getattr(view, 'queryset', None)
    model = getattr(queryset, 'model', None)
    if model is None:
        model = getattr(getattr(getattr(view, "serializer_class", None), "Meta", None), "model", None)
    if model is None or not tracked(model):
        return
    if action in ('list', 'retrieve'):
        rows = rows_from_data(response.data)
    elif action == 'profile' and model._meta.label_lower == 'hrms.employee':
        body = response.data
        if isinstance(body, dict) and isinstance(body.get('data'), dict):
            body = body['data']
        employee = body.get('employee') if isinstance(body, dict) else None
        rows = [employee] if isinstance(employee, dict) else []
    else:
        return
    branch_cache = {}
    for row in rows:
        pk = row.get('id')
        if pk is None:
            continue
        branch = row_branch(row, model, request)
        identity = {'model': model._meta.label_lower, 'record_id': str(pk), 'branch': branch}
        if model._meta.app_label in {'accounts', 'branches'}:
            identity['source_db'] = 'default'
        if branch is not None and model._meta.app_label == 'inventory':
            from apps.branches.models import Branch
            # Inventory endpoints always resolve catalogue and stock to a
            # physical schema. Cache branch info for the entire response.
            if branch not in branch_cache:
                branch_cache[branch] = Branch.objects.using('default').filter(pk=branch).values_list('tax_mode', flat=True).first()
            mode = branch_cache[branch]
            if mode in ('VAT', 'NON_VAT'):
                identity['source_db'] = f'tenant_{mode.lower()}_{branch}'
        row['_record_history'] = identity
