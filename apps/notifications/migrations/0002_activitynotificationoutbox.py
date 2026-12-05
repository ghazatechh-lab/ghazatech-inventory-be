from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('notifications', '0001_initial'),
        ('audit_logs', '0002_alter_auditlog_options_auditlog_after_values_and_more'),
    ]
    operations = [migrations.CreateModel(
        name='ActivityNotificationOutbox',
        fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('delivered_at', models.DateTimeField(blank=True, db_index=True, null=True)),
            ('event', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, to='audit_logs.auditlog')),
        ],
    )]
