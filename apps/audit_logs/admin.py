from django.contrib import admin
from .models import AuditLog


@admin.register(AuditLog)
class A(admin.ModelAdmin):
    list_display = ("created_at", "user", "module", "action", "branch")
    readonly_fields = ("created_at", "updated_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
