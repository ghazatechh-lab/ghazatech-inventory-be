"""Physical-tenant rack transfers. Stock quantity and valuation are not mutated."""
from apps.audit_logs.bulk_history import audited_update
import logging
from collections.abc import Mapping

from django.db import transaction
from django.db.models import Q
from rest_framework.exceptions import PermissionDenied, ValidationError
from apps.branches.models import Branch
from apps.branch_data.schema_routing import register_branch_connection
from apps.common.branch_access import get_user_branch_id
from apps.common.permission_helpers import is_admin_user
from .models import Product, ProductStock, ProductVariant, Rack, RackStockAllocation
from .rack_ops import rack_for_branch
from .serializers import variant_label

logger = logging.getLogger(__name__)


def has_transfer_permission(user, code):
    # Match the user-level permission source of truth, not role grants.
    check = getattr(user, "has_operation_permission", None)
    return bool(is_admin_user(user) or (check and check(code)))


def whole_number(value, field, *, minimum=1):
    try:
        if isinstance(value, bool) or str(value).strip() != str(int(value)):
            raise ValueError
        number = int(value)
        if number < minimum:
            raise ValueError
        return number
    except (TypeError, ValueError, OverflowError):
        raise ValidationError({field: 'Enter a valid whole number.'})


def transferable_quantity(balance, reserved, damaged):
    # Reservations and damage are warehouse-wide, not rack-specific. Keep a
    # conservative allowance in each source rack; do not sum these allowances.
    return max(0, int(balance) - int(reserved) - int(damaged))


def plan_transfer(source_balance, destination_balance, expected_source, expected_destination,
                  quantity, reserved, damaged):
    if source_balance != expected_source or destination_balance != expected_destination:
        raise ValidationError({'quantity': 'Rack balances changed. Refresh the product stock and try again.'})
    available = transferable_quantity(source_balance, reserved, damaged)
    if quantity <= 0 or quantity > available:
        raise ValidationError({'quantity': f'Only {available} units are available to transfer from this source.'})
    return source_balance - quantity, destination_balance + quantity


def record_transfer_audit(actor_id, before, after, description):
    # Audit records are central. Write only after the physical tenant commits;
    # an audit outage must not tell the caller to repeat a completed transfer.
    try:
        from apps.audit_logs.models import AuditLog
        AuditLog.objects.using('default').create(
            user_id=actor_id, branch_id=after['branch_id'], module='inventory',
            action='RACK_TRANSFER', description=description, object_type='rack_transfer',
            object_id=f"{after['branch_id']}:{after['stock_id']}",
            before_values=before, after_values=after,
        )
    except Exception:
        logger.exception('Rack transfer committed but central audit record failed: %s', after)


def permitted_branches(user):
    branches = Branch.objects.using('default').filter(
        is_active=True, tax_mode__in=('VAT', 'NON_VAT')
    )
    if not (has_transfer_permission(user, "branches.switch") or has_transfer_permission(user, "branches.view_all")):
        branches = branches.filter(pk=get_user_branch_id(user))
    return branches.order_by('branch_code', 'pk')


def resolve_branch(request, value):
    branch_id = whole_number(value, 'branch')
    branch = permitted_branches(request.user).filter(pk=branch_id).first()
    if branch is None:
        raise PermissionDenied('Select an accessible physical VAT or NON-VAT branch.')
    header = request.headers.get('X-Branch-ID')
    if header and str(header) != str(branch_id):
        raise ValidationError({'branch': 'Request branch and branch header must match.'})
    return branch, register_branch_connection(branch.pk, branch.tax_mode)


def stock_options(stock, allocations):
    assigned = sum(int(row.quantity) for row in allocations)
    physical = int(stock.current_stock)
    invalid = assigned > physical or any(row.rack.branch_id != stock.branch_id for row in allocations)
    unallocated = max(0, physical - assigned)
    def available(balance):
        return 0 if invalid else transferable_quantity(balance, stock.reserved_stock, stock.damaged_stock)
    return {
        'id': stock.pk, 'variant_id': stock.variant_id,
        'variant_label': variant_label(stock.variant), 'warehouse': stock.warehouse,
        'physical_quantity': physical, 'reserved_quantity': stock.reserved_stock,
        'damaged_quantity': stock.damaged_stock, 'allocated_quantity': assigned,
        'unallocated_quantity': unallocated, 'unallocated_available': available(unallocated),
        'allocation_invalid': invalid,
        'allocations': [
            {'rack_id': row.rack_id, 'rack_code': row.rack.rack_code,
             'rack_name': row.rack.rack_name, 'quantity': int(row.quantity),
             'available_quantity': available(row.quantity), 'is_active': row.rack.is_active}
            for row in allocations if row.quantity > 0
        ],
    }


def get_transfer_options(request):
    params = request.query_params
    if not params.get('branch'):
        return {'branches': list(permitted_branches(request.user).values(
            'id', 'branch_code', 'branch_name', 'tax_mode'
        ))}
    branch, alias = resolve_branch(request, params['branch'])
    products = Product.objects.using(alias).filter(branch_id=branch.pk, is_deleted=False)
    if not params.get('product'):
        search = str(params.get('search') or '').strip()
        if search:
            products = products.filter(Q(product_name__icontains=search) | Q(sku__icontains=search) |
                                       Q(barcode__icontains=search) | Q(compatible_models__icontains=search))
        page = whole_number(params.get('page', 1), 'page')
        start = (page - 1) * 50
        rows = list(products.order_by('product_name', 'pk').values('id', 'product_name', 'sku')[start:start + 51])
        return {'products': rows[:50], 'has_next': len(rows) > 50}
    product_id = whole_number(params['product'], 'product')
    product = products.filter(pk=product_id).first()
    if product is None:
        raise ValidationError({'product': 'Product not found in this branch.'})
    stocks = list(ProductStock.objects.using(alias).filter(product_id=product.pk, branch_id=branch.pk)
                  .select_related('variant').order_by('warehouse', 'variant_id', 'pk'))
    by_stock = {}
    for row in RackStockAllocation.objects.using(alias).filter(stock_id__in=[s.pk for s in stocks]).select_related('rack').order_by('rack__rack_code', 'pk'):
        by_stock.setdefault(row.stock_id, []).append(row)
    return {
        'product': {'id': product.pk, 'product_name': product.product_name, 'sku': product.sku},
        'stocks': [stock_options(stock, by_stock.get(stock.pk, [])) for stock in stocks],
        'racks': list(Rack.objects.using(alias).filter(branch_id=branch.pk, is_active=True)
                      .order_by('rack_code', 'pk').values('id', 'rack_code', 'rack_name')),
    }


def execute_transfer(request):
    data = request.data
    if not isinstance(data, Mapping):
        raise ValidationError({"detail": "Provide a JSON object describing the transfer."})
    branch, alias = resolve_branch(request, data.get('branch'))
    product_id = whole_number(data.get('product'), 'product')
    stock_id = whole_number(data.get('stock_id'), 'stock_id')
    if 'source_rack_id' not in data:
        raise ValidationError({'source_rack_id': 'Choose a source rack or unallocated stock.'})
    source_id = None if data['source_rack_id'] is None else whole_number(data['source_rack_id'], 'source_rack_id')
    destination_id = whole_number(data.get('destination_rack_id'), 'destination_rack_id')
    quantity = whole_number(data.get('quantity'), 'quantity')
    expected_source = whole_number(data.get('expected_source_quantity'), 'expected_source_quantity', minimum=0)
    expected_destination = whole_number(data.get('expected_destination_quantity'), 'expected_destination_quantity', minimum=0)
    if source_id == destination_id:
        raise ValidationError({'destination_rack_id': 'Source and destination must differ.'})

    with transaction.atomic(using=alias):
        # Serialize transfers for the same product, including rack links shared
        # by multiple warehouse rows. Stock locks coordinate with stock operations.
        product = Product.objects.using(alias).select_for_update().filter(
            pk=product_id, branch_id=branch.pk, is_deleted=False).first()
        if product is None:
            raise ValidationError({'product': 'Product not found in this branch.'})
        stock = ProductStock.objects.using(alias).select_for_update().filter(
            pk=stock_id, product_id=product.pk, branch_id=branch.pk).first()
        if stock is None:
            raise ValidationError({'stock_id': 'Stock row does not belong to this product and branch.'})
        if stock.variant_id is not None and not ProductVariant.objects.using(alias).filter(
            pk=stock.variant_id, product_id=product.pk
        ).exists():
            raise ValidationError({'stock_id': 'Stock variant does not belong to this product.'})
        destination = rack_for_branch(alias, branch.pk, destination_id)
        rows = list(RackStockAllocation.objects.using(alias).filter(stock_id=stock.pk).select_related('rack'))
        assigned = sum(int(row.quantity) for row in rows)
        if assigned > stock.current_stock or any(row.rack.branch_id != branch.pk for row in rows):
            raise ValidationError({'quantity': 'Rack allocations are inconsistent. Reconcile this warehouse before transferring.'})
        by_rack = {row.rack_id: row for row in rows}
        source = by_rack.get(source_id)
        if source_id is not None and source is None:
            raise ValidationError({'source_rack_id': 'The source rack has no allocation for this stock row.'})
        source_label = source.rack.rack_code if source is not None else 'Unallocated stock'
        target = by_rack.get(destination.pk)
        source_before = int(source.quantity) if source else int(stock.current_stock) - assigned
        destination_before = int(target.quantity) if target else 0
        source_after, destination_after = plan_transfer(
            source_before, destination_before, expected_source, expected_destination,
            quantity, stock.reserved_stock, stock.damaged_stock,
        )
        if source:
            if source_after:
                source.quantity = source_after
                source.save(using=alias, update_fields=['quantity', 'updated_at'])
            else:
                source.delete(using=alias)
        if target:
            target.quantity = destination_after
            target.save(using=alias, update_fields=['quantity', 'updated_at'])
        else:
            RackStockAllocation.objects.using(alias).create(
                stock_id=stock.pk, rack_id=destination.pk, quantity=quantity)

        # Keep the existing variant/rack lookup links used by stock overview and
        # stock filters consistent. Never remove a location still holding units
        # for the same variant in another warehouse.
        variant_id = stock.variant_id
        if variant_id is None and not product.has_variants:
            variant_id = ProductVariant.objects.using(alias).filter(
                product_id=product.pk, is_base=True).values_list('pk', flat=True).first()
        if variant_id:
            through = ProductVariant.racks.through
            through.objects.using(alias).get_or_create(productvariant_id=variant_id, rack_id=destination.pk)
            if source_id is not None and not RackStockAllocation.objects.using(alias).filter(
                stock__product_id=product.pk, stock__branch_id=branch.pk,
                stock__variant_id=stock.variant_id, rack_id=source_id, quantity__gt=0).exists():
                through.objects.using(alias).filter(productvariant_id=variant_id, rack_id=source_id).delete()
        # The legacy single rack pointer is only a fallback. If it points to an
        # emptied source, move it to the new rack without editing product prices.
        if source_id is not None and product.rack_id == source_id and not RackStockAllocation.objects.using(alias).filter(
            stock__product_id=product.pk, stock__branch_id=branch.pk, rack_id=source_id, quantity__gt=0).exists():
            audited_update(Product.objects.using(alias).filter(pk=product.pk), rack_id=destination.pk)
        result = {'stock_id': stock.pk, 'product_id': product.pk, 'branch_id': branch.pk,
                  'source_rack_id': source_id, 'destination_rack_id': destination.pk,
                  'quantity': quantity, 'source_quantity': source_after,
                  'destination_quantity': destination_after,
                  'physical_quantity': int(stock.current_stock),
                  'product_name': product.product_name, 'sku': product.sku,
                  'warehouse': stock.warehouse, 'source_label': source_label,
                  'destination_label': destination.rack_code,
                  'actor_name': request.user.full_name or request.user.get_full_name() or request.user.username}
        before = {**result, 'source_quantity': source_before, 'destination_quantity': destination_before}
        actor_id = request.user.pk
        description = f'Rack transfer: {quantity} unit(s) of {product.sku} from {source_label} to {destination.rack_code}.'
        transaction.on_commit(
            lambda: record_transfer_audit(actor_id, before, result, description), using=alias
        )
        return result



def get_transfer_history(request):
    """Read only committed rack transfer audit events for permitted branches."""
    from apps.audit_logs.models import AuditLog
    from django.db.models import Sum
    from django.db.models.fields.json import KeyTextTransform
    from django.db.models.functions import Cast
    from django.db.models import IntegerField
    params = request.query_params
    branches = permitted_branches(request.user)
    if params.get('history_branch'):
        branch_id = whole_number(params['history_branch'], 'history_branch')
        if not branches.filter(pk=branch_id).exists():
            raise PermissionDenied('Select an accessible physical branch.')
        branches = branches.filter(pk=branch_id)
    qs = AuditLog.objects.using('default').filter(
        module='inventory', action='RACK_TRANSFER', object_type='rack_transfer',
        branch_id__in=list(branches.values_list('pk', flat=True)),
    )
    search = str(params.get('search') or '').strip()[:200]
    if search:
        qs = qs.filter(Q(description__icontains=search) | Q(branch__branch_code__icontains=search) |
                       Q(after_values__product_name__icontains=search) | Q(after_values__sku__icontains=search) |
                       Q(user__username__icontains=search))
    page = whole_number(params.get('page', 1), 'page')
    size = min(100, whole_number(params.get('page_size', 12), 'page_size'))
    count = qs.count()
    total_quantity = qs.aggregate(total=Sum(Cast(KeyTextTransform('quantity', 'after_values'), IntegerField())))['total'] or 0
    rows = []
    for log in qs.select_related('user', 'branch').order_by('-created_at', '-pk')[(page-1)*size:page*size]:
        data = log.after_values or {}
        before = log.before_values or {}
        rows.append({
            'id': log.pk, 'reference': f'RT-{log.pk}', 'created_at': log.created_at,
            'branch_code': log.branch.branch_code if log.branch else '',
            'actor': data.get('actor_name') or (log.user.full_name or log.user.get_full_name() or log.user.username if log.user else 'Unknown'),
            'product_name': data.get('product_name'), 'sku': data.get('sku'),
            'product_id': data.get('product_id'), 'warehouse': data.get('warehouse'),
            'source': data.get('source_label') or ('Unallocated stock' if data.get('source_rack_id') is None else f"Rack #{data['source_rack_id']}"),
            'destination': data.get('destination_label') or f"Rack #{data.get('destination_rack_id')}",
            'quantity': data.get('quantity'), 'description': log.description,
            'source_before': before.get('source_quantity'), 'source_after': data.get('source_quantity'),
            'destination_before': before.get('destination_quantity'), 'destination_after': data.get('destination_quantity'),
            'physical_quantity': data.get('physical_quantity'),
        })
    return {'count': count, 'total_quantity': total_quantity,
            'branch_count': qs.values('branch_id').distinct().order_by().count(),
            'results': rows, 'has_next': page*size < count}


def rack_transfer_request(request):
    if not has_transfer_permission(request.user, 'inventory.rack_transfers.view'):
        raise PermissionDenied('Rack Transfer view permission is required.')
    if request.method == 'POST':
        if not has_transfer_permission(request.user, 'inventory.rack_transfers.create'):
            raise PermissionDenied('Rack Transfer creation permission is required.')
        return execute_transfer(request)
    if request.query_params.get('history') == '1':
        return get_transfer_history(request)
    return get_transfer_options(request)
