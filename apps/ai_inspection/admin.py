from django.contrib import admin

from .models import AIDamageReport


@admin.register(AIDamageReport)
class AIDamageReportAdmin(admin.ModelAdmin):
    list_display = [
        "id",
        "device_photo",
        "predicted_label",
        "confidence",
        "is_uncertain",
        "status",
        "technician_decision",
        "model_version",
        "created_at",
    ]
    list_filter = ["status", "predicted_label", "technician_decision", "is_uncertain"]
