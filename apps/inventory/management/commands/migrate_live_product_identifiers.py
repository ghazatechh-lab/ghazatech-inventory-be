"""Review and apply the identifier migration to existing physical schemas."""
from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.db.migrations.executor import MigrationExecutor

from apps.branch_data.schema_routing import branch_alias, register_branch_connection
from apps.branches.models import Branch

TARGET = ("inventory", "0025_live_product_identifiers")
INDEXES = {
    "unique_product_sku_per_branch",
    "unique_product_barcode_per_branch",
    "unique_unassigned_product_sku",
}


class Command(BaseCommand):
    help = "Review (default) or apply the live-product identifier indexes to every existing branch schema."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        targets = [(alias, "public") for alias in ("default", "vat", "non_vat")]
        for branch in Branch.objects.using("default").filter(
            tax_mode__in=["VAT", "NON_VAT"]
        ).order_by("pk"):
            _, schema = branch_alias(branch.pk, branch.tax_mode)
            targets.append((register_branch_connection(branch.pk, branch.tax_mode), schema))

        pending = []
        # Preflight all aliases before changing any schema.
        for alias, schema in targets:
            connection = connections[alias]
            with connection.cursor() as cursor:
                cursor.execute("SELECT current_schema()")
                if cursor.fetchone()[0] != schema:
                    raise CommandError(f"{alias}: expected schema {schema}, refusing to migrate.")
                cursor.execute("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname=%s AND tablename='inventory_product'", [schema])
                indexes = dict(cursor.fetchall())
                if not INDEXES.issubset(indexes):
                    raise CommandError(f"{alias}: required product indexes are missing. Inspect schema first.")
                cursor.execute("""
                    SELECT branch_id, lower(sku), count(*)
                    FROM inventory_product WHERE NOT is_deleted
                    GROUP BY branch_id, lower(sku) HAVING count(*) > 1 LIMIT 1
                """)
                if cursor.fetchone():
                    raise CommandError(f"{alias}: active SKU duplicates differ only in letter case. Resolve duplicates before migrating.")
            executor = MigrationExecutor(connection)
            if TARGET in executor.loader.applied_migrations:
                if not all("is_deleted" in indexes[name] for name in INDEXES):
                    raise CommandError(f"{alias}: migration recorded but indexes do not match. Inspect schema.")
                self.stdout.write(f"{alias}: already applied")
                continue
            plan = executor.migration_plan([TARGET])
            if [(migration.app_label, migration.name, backward) for migration, backward in plan] != [(TARGET[0], TARGET[1], False)]:
                raise CommandError(f"{alias}: unexpected migration plan; apply prerequisite migrations or resolve conflicting migration branches first.")
            pending.append(alias)
            self.stdout.write(f"{alias}: ready")
        if not options["apply"]:
            self.stdout.write("Dry run only. Run again with --apply during a maintenance window.")
            return
        for alias in pending:
            executor = MigrationExecutor(connections[alias])
            executor.migrate([TARGET])
            self.stdout.write(self.style.SUCCESS(f"{alias}: migrated"))
