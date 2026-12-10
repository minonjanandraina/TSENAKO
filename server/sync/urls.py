from django.urls import path

from . import views

urlpatterns = [
    path("sync/manifest", views.manifest, name="sync-manifest"),
    path("sync/push", views.push, name="sync-push"),
    path("sync/pull", views.pull, name="sync-pull"),
    path("sync/logs", views.logs, name="sync-logs"),
    path("sync/status", views.status, name="sync-status"),
    path("devices", views.devices, name="devices"),
    path("devices/<int:pk>/revoke", views.device_revoke, name="device-revoke"),
]
