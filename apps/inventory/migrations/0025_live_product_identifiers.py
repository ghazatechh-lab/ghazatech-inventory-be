from django.db import migrations, models
from django.db.models.functions import Lower


class Migration(migrations.Migration):
    dependencies = [("inventory", "0024_product_created_by_username")]

    operations = [
        migrations.RemoveConstraint("product", "unique_product_sku_per_branch"),
        migrations.RemoveConstraint("product", "unique_product_barcode_per_branch"),
        migrations.RemoveConstraint("product", "unique_unassigned_product_sku"),
        migrations.AddConstraint(
            "product",
            models.UniqueConstraint(
                "branch", Lower("sku"),
                condition=models.Q(branch__isnull=False, is_deleted=False),
                name="unique_product_sku_per_branch",
            ),
        ),
        migrations.AddConstraint(
            "product",
            models.UniqueConstraint(
                fields=("branch", "barcode"),
                condition=models.Q(branch__isnull=False, barcode__isnull=False, is_deleted=False),
                name="unique_product_barcode_per_branch",
            ),
        ),
        migrations.AddConstraint(
            "product",
            models.UniqueConstraint(
                Lower("sku"),
                condition=models.Q(branch__isnull=True, is_deleted=False),
                name="unique_unassigned_product_sku",
            ),
        ),
    ]
