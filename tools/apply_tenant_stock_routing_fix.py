#!/usr/bin/env python3
"""Safely patch Inventory stock mutation routing for tenant-loaded products.

Run from Inventory project root. Uses AST to find precise function boundaries,
backs up existing source, and leaves unrelated code unchanged.
"""
import argparse
import ast
import pathlib
import py_compile
import shutil
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[2]
TARGET = ROOT / 'backend/apps/inventory/services.py'

NEW_ADJUST = '''def adjust_stock(*args, **kwargs):
    """Mutate stock on the product's physical tenant connection when available.

    Legacy/shared products retain the existing database_alias_for_branch path.
    Never copy a tenant product into an unrelated legacy database.
    """
    branch = kwargs.get("branch")
    if branch is None:
        raise ValueError("branch is required for stock mutation")

    product = kwargs.get("product")
    source_alias = getattr(getattr(product, "_state", None), "db", None)
    if source_alias and source_alias.startswith("tenant_"):
        from apps.branch_data.schema_routing import register_branch_connection

        expected = register_branch_connection(branch.pk, branch.tax_mode)
        if source_alias != expected or getattr(product, "branch_id", None) != branch.pk:
            raise ValueError("Product does not belong to the selected tenant branch")
        using = expected
    else:
        using = database_alias_for_branch(branch)

    with transaction.atomic(using=using):
        # All stock and movement writes must use this *same* transaction alias.
        return _adjust_stock_locked(*args, **kwargs, _stock_using=using)
'''

STOCK_ROUTING = '''    # The outer adjust_stock() transaction owns this connection. In particular,
    # a product loaded from tenant_vat_2 must never be mirrored or updated in vat.
    using = _ignored.get("_stock_using")
    if using is None:
        using = ensure_catalog_in_branch_db(product, branch, variant=variant)
    else:
        if using.startswith("tenant_"):
            if not Product.objects.using(using).filter(
                pk=product.pk, branch_id=branch.pk, sku=product.sku,
            ).exists():
                raise ValueError("Product is missing or mismatched in tenant schema")
            if variant is not None and not ProductVariant.objects.using(using).filter(
                pk=variant.pk, product_id=product.pk,
            ).exists():
                raise ValueError("Variant does not belong to this tenant product")
        else:
            # Retain the legacy mirror behavior for existing legacy callers.
            using = ensure_catalog_in_branch_db(product, branch, variant=variant)
'''


def function_node(tree, name):
    matches = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name]
    if len(matches) != 1:
        raise RuntimeError(f'Expected exactly one {name} function, found {len(matches)}')
    return matches[0]


def updated_source(source):
    tree = ast.parse(source)
    adjust = function_node(tree, 'adjust_stock')
    locked = function_node(tree, '_adjust_stock_locked')
    lines = source.splitlines(keepends=True)
    old_adjust = ''.join(lines[adjust.lineno - 1:adjust.end_lineno])
    if 'source_alias.startswith("tenant_")' in old_adjust and '_stock_using=using' in old_adjust:
        print('Stock routing fix already present.')
        return source
    if 'using = database_alias_for_branch(branch)' not in old_adjust or 'return _adjust_stock_locked(*args, **kwargs)' not in old_adjust:
        raise RuntimeError('adjust_stock changed significantly; refusing automatic replacement')
    if 'normalized_warehouse = str(warehouse or "").strip()' not in source:
        raise RuntimeError('Unexpected _adjust_stock_locked structure')
    lock_lines = lines[locked.lineno - 1:locked.end_lineno]
    lock_text = ''.join(lock_lines)
    old_routing = '    using = ensure_catalog_in_branch_db(product, branch, variant=variant)\n'
    if lock_text.count(old_routing) != 1:
        raise RuntimeError('Could not safely identify the _adjust_stock_locked routing statement')
    lock_text = lock_text.replace(old_routing, STOCK_ROUTING, 1)
    # Drop the branch-routed decorator for this service only. Its branch-only
    # resolution starts a second, incorrect legacy DB transaction.
    deco_lines = [(d.lineno, d.end_lineno) for d in locked.decorator_list]
    if not any('routed_atomic' in ''.join(lines[a-1:b]) for a,b in deco_lines):
        raise RuntimeError('Expected @routed_atomic on _adjust_stock_locked; review current source')
    replacements = []
    replacements.append((adjust.lineno - 1, adjust.end_lineno, NEW_ADJUST))
    replacements.append((locked.lineno - 1, locked.end_lineno, lock_text))
    for a,b in deco_lines:
        if 'routed_atomic' in ''.join(lines[a-1:b]):
            replacements.append((a-1,b,''))
    for start,end,replacement in sorted(replacements, reverse=True):
        lines[start:end] = [replacement]
    result = ''.join(lines)
    ast.parse(result)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    source = TARGET.read_text()
    result = updated_source(source)
    if source == result:
        return
    if args.check:
        print('CHECK OK: tenant stock routing fix is applicable; no files modified.')
        return
    backup = TARGET.with_name(TARGET.name + '.bak.' + datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S'))
    shutil.copy2(TARGET, backup)
    TARGET.write_text(result)
    print('Updated:', TARGET)
    print('Backup:', backup)
    print('Rebuild the backend container, then retry the initial quantity action.')

if __name__ == '__main__':
    main()
