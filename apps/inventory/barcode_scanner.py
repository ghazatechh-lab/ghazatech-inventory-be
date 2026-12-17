"""Read-only exact barcode lookup; all inventory queries use physical tenant aliases."""
from django.db.models import Q
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated

from apps.branch_data.schema_routing import register_branch_connection
from apps.branches.models import Branch
from apps.common.branch_access import get_user_branch_id
from apps.common.permission_helpers import is_admin_user
from apps.common.response import ok

from .models import Product, ProductStock, ProductVariant, RackStockAllocation, Rack

VIEW = "inventory.barcode_scanner.view"
SCAN = "inventory.barcode_scanner.scan"


def allowed(user, code):
    # User-level operation grants only (role permissions are not inherited).
    check = getattr(user, "has_operation_permission", None)
    return bool(is_admin_user(user) or (check and check(code)))


def resolve_branches(request):
    user = request.user
    all_allowed = allowed(user, "branches.view_all")
    switch_allowed = all_allowed or allowed(user, "branches.switch")
    raw = request.query_params.get("branch")
    if raw is None:
        raw = request.headers.get("X-Branch-ID")
    assigned = get_user_branch_id(user)
    if raw in (None, "", "all", "ALL"):
        if all_allowed:
            return Branch.objects.using("default").filter(
                is_active=True, tax_mode__in=("VAT", "NON_VAT")
            ).order_by("pk")
        raw = assigned
    try:
        branch_id = int(raw)
        if branch_id <= 0:
            raise ValueError
    except (ValueError, TypeError):
        raise ValidationError({"branch": "Select an active physical branch."})
    if not switch_allowed and branch_id != assigned:
        raise PermissionDenied("You can only scan stock in your assigned branch.")
    branches = Branch.objects.using("default").filter(is_active=True)
    branch = branches.filter(pk=branch_id).first()
    if branch is None:
        raise ValidationError({"branch": "Invalid or inactive branch."})
    if branch.tax_mode in ("VAT", "NON_VAT"):
        return [branch]
    if all_allowed:
        return branches.filter(tax_mode__in=("VAT", "NON_VAT")).order_by("pk")
    raise PermissionDenied("Consolidated scanning requires View All Branches permission.")


def attribute_values(variants, keys):
    values = set()
    for variant in variants:
        if not isinstance(variant.attributes, dict):
            continue
        for key, value in variant.attributes.items():
            normalized = "".join(ch for ch in str(key).lower() if ch.isalnum())
            if normalized in keys and isinstance(value, (str, int, float)) and str(value).strip():
                values.add(str(value).strip())
    return sorted(values)


def stock_totals(stocks):
    return {
        "available_quantity": sum(s.total_available_quantity for s in stocks),
        "reserved_quantity": sum(int(s.reserved_stock) for s in stocks),
        "total_stock": sum(int(s.current_stock) for s in stocks),
    }


def product_result(request, branch, alias, product):
    stocks = list(ProductStock.objects.using(alias).filter(
        product_id=product.pk, branch_id=branch.pk
    ).order_by("pk"))
    stock_by_id = {stock.pk: stock for stock in stocks}
    allocations = RackStockAllocation.objects.using(alias).filter(
        stock_id__in=stock_by_id, rack__branch_id=branch.pk, quantity__gt=0
    ).select_related("rack").order_by("rack__rack_code", "stock_id")
    locations = {}
    for allocation in allocations:
        rack = allocation.rack
        warehouse = stock_by_id[allocation.stock_id].warehouse
        key = (rack.pk, warehouse)
        if key not in locations:
            locations[key] = {
                "rack_id": rack.pk, "rack_code": rack.rack_code,
                "rack_name": rack.rack_name, "warehouse": warehouse,
                "quantity": 0, "is_active": rack.is_active,
            }
        locations[key]["quantity"] += int(allocation.quantity)

    variants = list(ProductVariant.objects.using(alias).filter(
        product_id=product.pk, is_active=True
    ))
    totals = stock_totals(stocks)
    allocated = sum(row["quantity"] for row in locations.values())
    # A configured rack is not proof that stock is currently allocated there.
    configured = []
    if not locations:
        rack_ids = {product.rack_id} if product.rack_id else set()
        for variant in variants:
            rack_ids.update(variant.racks.using(alias).values_list("pk", flat=True))
        configured = list(Rack.objects.using(alias).filter(
            pk__in=rack_ids, branch_id=branch.pk
        ).order_by("rack_code").values("rack_code", "rack_name", "is_active"))

    return {
        "resource_key": f"{branch.pk}:{product.pk}",
        "branch_id": branch.pk,
        "branch_name": branch.branch_name,
        "branch_code": branch.branch_code,
        "product_name": product.product_name,
        "sku": product.sku,
        "barcode": product.barcode,
        "condition": product.get_condition_display(),
        "unit": product.unit,
        "is_active": product.is_active,
        "image_url": request.build_absolute_uri(product.product_image.url) if product.product_image else None,
        # No dedicated Part No / Quality columns exist in this catalogue.
        # Return recorded variant attributes rather than guessing from the name.
        "part_numbers": attribute_values(variants, {"partno", "partnumber", "pn", "manufacturerpartnumber", "mpn"}),
        "qualities": attribute_values(variants, {"quality", "productquality", "authenticity"}),
        **totals,
        "racks": list(locations.values()),
        "configured_racks": configured,
        "unallocated_quantity": max(0, totals["total_stock"] - allocated),
        "allocation_mismatch": allocated > totals["total_stock"],
    }


@never_cache
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def barcode_scan(request):
    if not (allowed(request.user, VIEW) and allowed(request.user, SCAN)):
        raise PermissionDenied("Barcode Scanner view and scan permissions are required.")
    code = request.query_params.get("code", "")
    if not code.strip() or len(code) > 100:
        raise ValidationError({"code": "Enter a barcode or SKU of up to 100 characters."})
    results = []
    for branch in resolve_branches(request):
        alias = register_branch_connection(branch.pk, branch.tax_mode)
        # Exact match only; do not return similar products or other branch rows.
        products = Product.objects.using(alias).filter(
            branch_id=branch.pk, is_deleted=False
        ).filter(Q(sku=code) | Q(barcode=code)).order_by("pk")
        for product in products:
            results.append(product_result(request, branch, alias, product))
    return ok({"code": code, "results": results})
