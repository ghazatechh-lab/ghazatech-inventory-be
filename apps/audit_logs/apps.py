from django.apps import AppConfig


class AuditLogsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.audit_logs"

    def ready(self):
        from .record_history import connect_signals
        connect_signals()
