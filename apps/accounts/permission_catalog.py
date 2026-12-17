PERMISSION_GROUPS = [
    {
        "module": "branches",
        "label": "Branch Access",
        "resources": [
            {
                "resource": "active_branch",
                "label": "Active Branch",
                "code_prefix": "branches",
                "actions": ["switch", "view_all"],
                "action_labels": {
                    "switch": "Change Active Branch",
                    "view_all": "View All Branches",
                },
                "action_descriptions": {
                    "switch": (
                        "Allow this user to change the active working "
                        "branch from the page header."
                    ),
                    "view_all": (
                        "Allow this user to select All Branches and "
                        "view combined branch-scoped records."
                    ),
                },
            },
        ],
    },
    {
        "module": "inventory",
        "label": "Inventory",
        "resources": [
            {
                "resource": "categories",
                "label": "Categories",
                "actions": ["view", "create", "edit", "delete"],
            },
            {
                "resource": "brands",
                "label": "Brands",
                "actions": ["view", "create", "edit", "delete"],
            },
            {
                "resource": "racks",
                "label": "Racks",
                "actions": ["view", "create", "edit", "delete"],
            },
            {
                "resource": "products",
                "label": "Products",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "import",
                    "export",
                ],
            },
            {
                "resource": "barcode_scanner",
                "label": "Barcode Scanner",
                "actions": ["view", "scan"],
            },
            {
                "resource": "stock",
                "label": "Stock",
                "actions": ["view", "export"],
            },
            {
                "resource": "movements",
                "label": "Stock Movements",
                "actions": ["view", "export"],
            },
            {
                "resource": "adjustments",
                "label": "Stock Adjustments",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "cancel",
                ],
            },
            {
                "resource": "transfers",
                "label": "Stock Transfers",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "cancel",
                    "dispatch",
                    "receive",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "rack_transfers",
                "label": "Rack Transfer",
                "actions": ["view", "create"],
            },
            {
                "resource": "low_stock",
                "label": "Low Stock",
                "actions": ["view", "export"],
            },
        ],
    },
    {
        "module": "purchase",
        "label": "Purchase",
        "resources": [
            {
                "resource": "suppliers",
                "label": "Suppliers",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "export",
                ],
            },
            {
                "resource": "purchase_orders",
                "label": "Purchase Orders",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "cancel",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "shipments",
                "label": "Purchase Shipments",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "confirm",
                    "receive",
                    "qc",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "grn",
                "label": "Goods Received Notes",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "confirm",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "supplier_bills",
                "label": "Supplier Bills",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "cancel",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "supplier_payments",
                "label": "Supplier Payments",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "supplier_returns",
                "label": "Supplier Returns",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "cancel",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "vendor_credits",
                "label": "Vendor Credits",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "expenses",
                "label": "Purchase Expenses",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "print",
                    "export",
                ],
            },
        ],
    },
    {
        "module": "sales",
        "label": "Sales",
        "resources": [
            {
                "resource": "customers",
                "label": "Customers",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "export",
                ],
            },
            {
                "resource": "quotations",
                "label": "Quotations",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "convert",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "sales_orders",
                "label": "Sales Orders",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "cancel",
                    "convert",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "delivery_notes",
                "label": "Delivery Notes",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "deliver",
                    "cancel",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "invoices",
                "label": "Invoices",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "cancel",
                    "record_payment",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "pos",
                "label": "Direct Sale / POS",
                "actions": ["view", "create", "print"],
            },
            {
                "resource": "service",
                "label": "Service & Repair",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "assign",
                    "complete",
                    "create_invoice",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "sales_payments",
                "label": "Sales Payments",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "sales_returns",
                "label": "Sales Returns",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "cancel",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "credit_notes",
                "label": "Credit Notes",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "cancel",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "price_lists",
                "label": "Price Lists & Discounts",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "export",
                ],
            },
            {
                "resource": "selling",
                "label": "Selling Controls",
                "actions": ["discount", "price_override"],
                "action_labels": {
                    "discount": "Apply Sales Discount",
                    "price_override": "Override Selling Price",
                },
            },
        ],
    },
    {
        "module": "accounting",
        "label": "Accounting",
        "resources": [
            {
                "resource": "dashboard",
                "label": "Dashboard",
                "actions": ["view"],
            },
            {
                "resource": "chart_of_accounts",
                "label": "Chart of Accounts",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "export",
                ],
            },
            {
                "resource": "journal_entries",
                "label": "Journal Entries",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "post",
                    "reverse",
                    "export",
                    "print",
                ],
            },
            {
                "resource": "general_ledger",
                "label": "General Ledger",
                "actions": ["view", "export", "print"],
            },
            {
                "resource": "receivables",
                "label": "Accounts Receivable",
                "actions": ["view", "export", "print"],
            },
            {
                "resource": "payables",
                "label": "Accounts Payable",
                "actions": ["view", "export", "print"],
            },
            {
                "resource": "bank_cash",
                "label": "Bank & Cash",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "export",
                ],
            },
            {
                "resource": "cash_registers",
                "label": "Cash Registers",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "close",
                    "export",
                ],
            },
            {
                "resource": "fixed_assets",
                "label": "Fixed Assets",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "export",
                ],
            },
            {
                "resource": "tax",
                "label": "VAT / Tax",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "export",
                ],
            },
            {
                "resource": "budgeting",
                "label": "Budgeting",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "export",
                ],
            },
            {
                "resource": "period_close",
                "label": "Period Close",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "close",
                ],
            },
            {
                "resource": "branch_consolidation",
                "label": "Branch Consolidation",
                "actions": ["view", "export", "print"],
            },
        ],
    },
    {
        "module": "hrms",
        "label": "HRMS",
        "resources": [
            {
                "resource": "employees",
                "label": "Employees",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "export",
                ],
            },
            {
                "resource": "departments",
                "label": "Departments",
                "actions": ["view", "create", "edit", "delete"],
            },
            {
                "resource": "designations",
                "label": "Designations",
                "actions": ["view", "create", "edit", "delete"],
            },
            {
                "resource": "attendance",
                "label": "Attendance",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "export",
                ],
            },
            {
                "resource": "leaves",
                "label": "Leave Requests",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "approve",
                    "reject",
                    "export",
                ],
            },
            {
                "resource": "payroll",
                "label": "Payroll",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "approve",
                    "process",
                    "print",
                    "export",
                ],
            },
            {
                "resource": "salary_history",
                "label": "Salary History",
                "actions": ["view", "create", "edit"],
            },
            {
                "resource": "certificates_letters",
                "label": "Certificates & Letters",
                "actions": ["view", "create", "print", "export"],
            },
            {
                "resource": "document_expiry",
                "label": "Document Expiry",
                "actions": ["view", "export"],
            },
        ],
    },
    {
        "module": "fleet",
        "label": "Fleet Management",
        "resources": [
            {"resource": "dashboard", "label": "Fleet Dashboard", "actions": ["view"]},
            {"resource": "vehicles", "label": "Vehicles", "actions": ["view", "create", "edit", "delete"]},
            {"resource": "trips", "label": "Trips", "actions": ["view", "create", "edit", "delete"]},
            {"resource": "vehicle_documents", "label": "Vehicle Documents", "actions": ["view", "create", "edit", "delete"]},
        ],
    },
    {
        "module": "reports",
        "label": "Reports",
        "resources": [
            {
                "resource": "dashboard",
                "label": "Reports Dashboard",
                "actions": ["view", "export", "print"],
            },
            {
                "resource": "sales",
                "label": "Sales Reports",
                "actions": ["view", "export", "print"],
            },
            {
                "resource": "purchase",
                "label": "Purchase Reports",
                "actions": ["view", "export", "print"],
            },
            {
                "resource": "inventory",
                "label": "Inventory Reports",
                "actions": ["view", "export", "print"],
            },
            {
                "resource": "hrms",
                "label": "HRMS Reports",
                "actions": ["view", "export", "print"],
            },
            {
                "resource": "finance",
                "label": "Finance Reports",
                "actions": ["view", "export", "print"],
            },
        ],
    },
    {
        "module": "settings",
        "label": "Settings & Security",
        "resources": [
            {
                "resource": "branches",
                "label": "Branches",
                "actions": ["view", "create", "edit", "delete"],
            },
            {
                "resource": "users",
                "label": "Users",
                "actions": [
                    "view",
                    "create",
                    "edit",
                    "delete",
                    "activate",
                ],
            },
            {
                "resource": "roles",
                "label": "Roles",
                "actions": ["view", "create", "edit", "delete"],
            },
            {
                "resource": "audit_logs",
                "label": "Audit Logs",
                "actions": ["view", "export"],
            },
            {
                "resource": "record_history",
                "label": "Record History (Added, Updated & Deleted)",
                "actions": ["view"],
            },
            {
                "resource": "settings",
                "label": "System Settings",
                "actions": ["view", "edit"],
            },
        ],
    },
]


def permission_code(group, resource, action):
    code_prefix = resource.get("code_prefix")

    if code_prefix:
        return f"{code_prefix}.{action}"

    return f"{group['module']}." f"{resource['resource']}." f"{action}"


def all_permission_codes():
    return [
        permission_code(group, resource, action)
        for group in PERMISSION_GROUPS
        for resource in group["resources"]
        for action in resource["actions"]
    ]


def iter_permission_codes():
    yield from all_permission_codes()
