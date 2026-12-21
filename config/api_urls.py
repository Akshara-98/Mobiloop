from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.dashboard import api

router = DefaultRouter()
router.register(r"devices", api.DeviceViewSet, basename="api-device")
router.register(r"ai-reports", api.AIDamageReportViewSet, basename="api-ai-report")
router.register(r"loans", api.LoanViewSet, basename="api-loan")
router.register(r"loan-requests", api.LoanRequestViewSet, basename="api-loan-request")
router.register(r"waiting-list", api.WaitingListViewSet, basename="api-waiting-list")
router.register(r"transfers", api.TransferRequestViewSet, basename="api-transfer")
router.register(r"extensions", api.ExtensionRequestViewSet, basename="api-extension")
router.register(r"notifications", api.NotificationViewSet, basename="api-notification")

urlpatterns = [
    path("dashboard/stats/", api.dashboard_stats_api, name="api-dashboard-stats"),
    path("", include(router.urls)),
]
