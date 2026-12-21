"""Root URL configuration for MobiLoop."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("devices/", include("apps.devices.urls")),
    path("loans/", include("apps.loans.urls")),
    path("transfers/", include("apps.transfers.urls")),
    path("notifications/", include("apps.notifications.urls")),
    path("ai/", include("apps.ai_inspection.urls")),
    path("api/", include("config.api_urls")),
    path("", include("apps.dashboard.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
