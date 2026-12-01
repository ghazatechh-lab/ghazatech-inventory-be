from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0023_stockadjustment_rack_id")]

    operations = [
        migrations.AddField(
            model_name="product",
            name="created_by_username",
            field=models.CharField(max_length=150, blank=True, default="", editable=False),
        ),
    ]
