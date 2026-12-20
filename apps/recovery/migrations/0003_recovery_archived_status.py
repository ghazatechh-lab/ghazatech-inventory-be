from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("recovery", "0002_rename_recovery_re_status_74ed0f_idx_recovery_re_status_13d0f6_idx_and_more"),
    ]
    operations = [
        migrations.AlterField(
            model_name="recoveryrecord",
            name="status",
            field=models.CharField(
                choices=[
                    ("DELETED", "Deleted"),
                    ("RESTORED", "Restored"),
                    ("PERMANENTLY_DELETED", "Permanently deleted"),
                    ("PERMANENTLY_ARCHIVED", "Permanently archived"),
                ],
                db_index=True, default="DELETED", max_length=30,
            ),
        ),
    ]
