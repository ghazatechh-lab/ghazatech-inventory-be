import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("branch_data", "0003_dynamic_branch_schemas"),
        ("inventory", "0026_product_owned_stock_cascade"),
    ]

    operations = [
        migrations.AlterField(
            model_name="masterinventorysynclog", name="product",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="master_inventory_sync_logs", to="inventory.product",
            ),
        ),
        migrations.AlterField(
            model_name="masterinventorysynclog", name="variant",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.RESTRICT,
                related_name="master_inventory_sync_logs", to="inventory.productvariant",
            ),
        ),
    ]
