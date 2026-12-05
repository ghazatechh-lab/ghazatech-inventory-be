from django.urls import path
from .history_api import RecordHistoryView
from rest_framework.routers import DefaultRouter
from .views import AuditLogViewSet

r = DefaultRouter()
r.register("", AuditLogViewSet, basename="audit-log")
urlpatterns = [path("record-history/", RecordHistoryView.as_view(), name="record-history")] + r.urls
