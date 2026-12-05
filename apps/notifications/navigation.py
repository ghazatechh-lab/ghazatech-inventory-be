"""Only server-owned, allowlisted paths; deleted records use exact history."""
from urllib.parse import urlencode
from django.apps import apps
from django.conf import settings
from apps.branches.models import Branch
from apps.branch_data.schema_routing import register_branch_connection

DETAILS = {
    'inventory.product': '/inventory/products', 'customers.customer': '/customers',
    'suppliers.supplier': '/suppliers', 'sales.quotation': '/sales/quotations',
    'sales.salesorder': '/sales/orders', 'sales.salesinvoice': '/sales/invoices',
    'purchases.purchaseorder': '/purchases/orders', 'purchases.goodsreceivednote': '/purchases/grn',
    'purchases.supplierbill': '/purchases/supplier-bills', 'purchases.supplierpayment': '/purchases/supplier-payments',
    'purchases.supplierreturn': '/purchases/supplier-returns', 'purchases.vendorcredit': '/purchases/vendor-credits',
    'purchases.purchaseexpense': '/purchases/purchase-expenses', 'transfers.stocktransfer': '/transfers',
    'shipments.shipment': '/shipments', 'hrms.employee': '/hrms/employees', 'branches.branch': '/branches',
}
LISTS = {
    'inventory.brand': '/inventory/brands', 'inventory.category': '/inventory/categories',
    'inventory.rack': '/inventory/racks', 'inventory.productvariant': '/inventory/products',
    'inventory.productstock': '/inventory/stock', 'inventory.rackstockallocation': '/transfers/rack-transfer',
    'inventory.stockmovement': '/inventory/movements', 'inventory.stockadjustment': '/inventory/adjustments',
    'sales.possale': '/sales/pos', 'sales.salespayment': '/sales/payments', 'sales.deliverynote': '/sales/delivery-notes',
    'sales.salesreturn': '/sales/returns', 'sales.pricelist': '/sales/price-lists',
    'hrms.attendance': '/hrms/attendance', 'hrms.leaverequest': '/hrms/leaves',
    'hrms.payrollrun': '/hrms/payroll', 'hrms.payrollentry': '/hrms/payroll',
    'hrms.salaryrevision': '/hrms/salary-history', 'hrms.salarycertificate': '/hrms/certificates-letters',
    'hrms.employeeletter': '/hrms/certificates-letters', 'hrms.employeedocument': '/hrms/document-expiry',
    'finance.journalentry': '/finance/journal-entries', 'finance.journalline': '/finance/journal-entries',
    'finance.chartofaccount': '/finance/chart-of-accounts', 'finance.bankaccount': '/finance/bank-accounts',
    'finance.banktransaction': '/finance/bank-accounts', 'finance.cashregister': '/finance/cash-registers',
    'finance.receivableinvoice': '/finance/receivables', 'finance.receivablereceipt': '/finance/receivables',
    'finance.payablebill': '/finance/payables', 'finance.payablepayment': '/finance/payables',
    'finance.fixedasset': '/finance/fixed-assets', 'finance.budget': '/finance/budgeting',
    'finance.vatreturn': '/finance/tax', 'finance.accountingperiod': '/finance/period-close',
    'fleet.vehicle': '/fleet/vehicles', 'fleet.vehicletrip': '/fleet/trips',
    'service_repairs.servicejob': '/service-repairs/history', 'accounts.user': '/settings/users-roles',
    'accounts.role': '/settings/users-roles', 'recovery.recoveryrecord': '/recovery-centre',
}
# Child records without their own screens open their owning module list.
CHILD_LISTS = {
    'sales.quotationitem': '/sales/quotations', 'sales.salesorderitem': '/sales/orders',
    'sales.salesinvoiceitem': '/sales/invoices', 'sales.possaleitem': '/sales/pos',
    'sales.deliverynoteitem': '/sales/delivery-notes', 'sales.salesreturnitem': '/sales/returns',
    'sales.pricelistitem': '/sales/price-lists', 'sales.pricelistcustomer': '/sales/price-lists',
    'purchases.purchaseorderitem': '/purchases/orders', 'purchases.goodsreceiveditem': '/purchases/grn',
    'purchases.grnattachment': '/purchases/grn', 'purchases.supplierbillitem': '/purchases/supplier-bills',
    'purchases.supplierbillattachment': '/purchases/supplier-bills', 'purchases.supplierpaymentallocation': '/purchases/supplier-payments',
    'purchases.supplierpaymentattachment': '/purchases/supplier-payments', 'purchases.supplierreturnitem': '/purchases/supplier-returns',
    'purchases.supplierreturnattachment': '/purchases/supplier-returns', 'purchases.vendorcredititem': '/purchases/vendor-credits',
    'purchases.vendorcreditapplication': '/purchases/vendor-credits', 'purchases.vendorcreditattachment': '/purchases/vendor-credits',
    'purchases.purchaseexpenseattachment': '/purchases/purchase-expenses', 'transfers.stocktransferitem': '/transfers',
    'shipments.shipmentitem': '/shipments', 'shipments.shipmenttrackinglog': '/shipments',
    'suppliers.supplierdocument': '/suppliers', 'service_repairs.servicecharge': '/service-repairs/history',
    'fleet.vehicledocument': '/fleet/vehicles',
}


# Parent identities are captured from the actual model FK, not client inputs.
PARENT_FIELDS = {
    'inventory.productvariant': ('product', 'inventory.product'),
    'sales.quotationitem': ('quotation', 'sales.quotation'),
    'sales.salesorderitem': ('sales_order', 'sales.salesorder'),
    'sales.salesinvoiceitem': ('invoice', 'sales.salesinvoice'),
    'purchases.purchaseorderitem': ('purchase_order', 'purchases.purchaseorder'),
    'purchases.goodsreceiveditem': ('grn', 'purchases.goodsreceivednote'),
    'purchases.grnattachment': ('grn', 'purchases.goodsreceivednote'),
    'purchases.supplierbillitem': ('bill', 'purchases.supplierbill'),
    'purchases.supplierbillattachment': ('bill', 'purchases.supplierbill'),
    'purchases.supplierpaymentallocation': ('payment', 'purchases.supplierpayment'),
    'purchases.supplierpaymentattachment': ('payment', 'purchases.supplierpayment'),
    'purchases.supplierreturnitem': ('supplier_return', 'purchases.supplierreturn'),
    'purchases.supplierreturnattachment': ('supplier_return', 'purchases.supplierreturn'),
    'purchases.vendorcredititem': ('vendor_credit', 'purchases.vendorcredit'),
    'purchases.vendorcreditapplication': ('vendor_credit', 'purchases.vendorcredit'),
    'purchases.vendorcreditattachment': ('vendor_credit', 'purchases.vendorcredit'),
    'transfers.stocktransferitem': ('transfer', 'transfers.stocktransfer'),
    'shipments.shipmentitem': ('shipment', 'shipments.shipment'),
    'shipments.shipmenttrackinglog': ('shipment', 'shipments.shipment'),
    'suppliers.supplierdocument': ('supplier', 'suppliers.supplier'),
}


def parent_identity(instance):
    spec = PARENT_FIELDS.get(instance._meta.label_lower)
    if spec:
        field, model = spec
        pk = instance.__dict__.get(field + '_id')
        if pk is not None:
            return {'model': model, 'record_id': str(pk)}
    return None


def history_target(event):
    meta = event.after_values or {}
    params = {'model': event.object_type, 'record_id': meta.get('record_id') or '',
              'source_db': meta.get('source_db') or '', 'branch': meta.get('branch_id') or 'global'}
    return {'path': '/record-history?' + urlencode(params), 'branch_id': None}


def target_for(event):
    fallback = history_target(event)
    meta = event.after_values or {}
    label = event.object_type
    pk = str(meta.get('record_id') or '')
    source = meta.get('source_db')
    branch_id = meta.get('branch_id')
    if event.action == 'DELETED' or not pk.isdecimal():
        return fallback
    branch = Branch.objects.using('default').filter(pk=branch_id, is_active=True).first() if branch_id else None
    if branch_id and branch is None:
        return fallback
    module = label.split('.')[0]
    if source != 'default':
        if not branch or branch.tax_mode not in ('VAT', 'NON_VAT'):
            return fallback
        expected = f'tenant_{branch.tax_mode.lower()}_{branch.pk}'
        if source == expected:
            if module not in {'inventory', 'suppliers'}:
                from apps.branch_data.services import database_alias_for_branch
                if database_alias_for_branch(branch.pk) != source:
                    return fallback
            alias = register_branch_connection(branch.pk, branch.tax_mode)
        elif (source == branch.tax_mode.lower() and module in {'sales', 'purchases', 'customers', 'finance', 'shipments'}
              and not getattr(settings, 'GHAZA_SCHEMA_COMBINED_READS', False)
              and not getattr(settings, 'GHAZA_SCHEMA_WRITE_ROUTING', False)):
            from apps.branch_data.services import database_alias_for_branch
            if database_alias_for_branch(branch.pk) != source:
                return fallback
            alias = source
        else:
            return fallback
    else:
        alias = 'default'
    # Do not navigate a tenant-scoped detail to a different storage identity.
    # Shared configuration is safe; ambiguous default business records use history.
    if source == 'default' and module not in {'accounts', 'branches', 'hrms', 'fleet', 'transfers', 'service_repairs', 'recovery'}:
        return fallback
    if source == 'default' and module not in {'accounts', 'branches'} and getattr(settings, 'GHAZA_SCHEMA_WRITE_ROUTING', False):
        return fallback
    parent = meta.get('navigation_parent') or {}
    if label in PARENT_FIELDS and parent.get('model') == PARENT_FIELDS[label][1] and str(parent.get('record_id') or '').isdecimal():
        label, pk = parent['model'], str(parent['record_id'])
    if label in DETAILS:
        model = apps.get_model(label)
        qs = model._base_manager.using(alias).filter(pk=pk)
        fields = {f.name for f in model._meta.concrete_fields}
        if branch and 'branch' in fields:
            qs = qs.filter(branch_id=branch.pk)
        if branch and 'from_branch' in fields:
            qs = qs.filter(from_branch_id=branch.pk)
        if any(f.name == 'is_deleted' for f in model._meta.concrete_fields):
            qs = qs.filter(is_deleted=False)
        if not qs.exists():
            return fallback
        path = f'{DETAILS[label]}/{pk}'
        if label == 'inventory.product' and branch:
            path += '?' + urlencode({'branch': branch.pk})
    else:
        path = LISTS.get(label) or CHILD_LISTS.get(label)
        if not path:
            return fallback
    return {'path': path, 'branch_id': branch.pk if branch and branch.tax_mode in ('VAT', 'NON_VAT') and module not in {'accounts', 'branches'} else None}
