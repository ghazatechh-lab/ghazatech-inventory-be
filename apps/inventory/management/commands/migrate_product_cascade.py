"""Apply only the product-owned cascade migrations to verified schemas."""
from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.db.migrations.executor import MigrationExecutor

from apps.branch_data.schema_routing import branch_alias, register_branch_connection
from apps.branches.models import Branch

INVENTORY = ("inventory", "0026_product_owned_stock_cascade")
SYNC = ("branch_data", "0004_product_owned_sync_cascade")
TARGETS = {INVENTORY, SYNC}


class Command(BaseCommand):
    help = "Review or apply product-owned cascade migrations across existing schemas."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        aliases = [(a, "public") for a in ("default", "vat", "non_vat")]
        for branch in Branch.objects.using("default").filter(
            tax_mode__in=["VAT", "NON_VAT"]
        ).order_by("pk"):
            _, schema = branch_alias(branch.pk, branch.tax_mode)
            aliases.append((register_branch_connection(branch.pk, branch.tax_mode), schema))

        pending = []
        for alias, schema in aliases:
            connection = connections[alias]
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_schema()")
                if cursor.fetchone()[0] != schema:
                    raise CommandError(f"{alias}: schema mismatch; refusing migration.")
                cursor.execute("SELECT to_regclass('inventory_product')")
                if cursor.fetchone()[0] is None:
                    raise CommandError(f"{alias}: product table missing.")
            executor = MigrationExecutor(connection)
            executor.loader.check_consistent_history(connection)
            # branch_data is master-only in legacy public VAT/NON_VAT, but
            # full tenant schemas have its table and need its migration state.
            targets = [INVENTORY] if alias in {"vat", "non_vat"} else [INVENTORY, SYNC]
            missing = [t for t in targets if t not in executor.loader.applied_migrations]
            if not missing:
                self.stdout.write(f"{alias}: already applied")
                continue
            plan = executor.migration_plan(missing)
            unexpected = [(m.app_label, m.name, back) for m, back in plan
                          if back or (m.app_label, m.name) not in TARGETS]
            if unexpected:
                raise CommandError(f"{alias}: unexpected prerequisite/rollback plan {unexpected}; inspect migration history first.")
            pending.append((alias, missing))
            self.stdout.write(f"{alias}: ready")
        if not options["apply"]:
            self.stdout.write("Dry run only. Run with --apply during a maintenance window.")
            return
        for alias, targets in pending:
            executor = MigrationExecutor(connections[alias])
            executor.migrate(targets)
            self.stdout.write(self.style.SUCCESS(f"{alias}: migrated"))
