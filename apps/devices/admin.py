from django.contrib import admin

from .models import Device, DeviceCategory, DevicePhoto, Feedback, InspectionLog


@admin.register(DeviceCategory)
class DeviceCategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "default_loan_days", "max_extensions"]
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ["name", "category", "status", "condition", "city", "times_transferred", "needs_attention"]
    list_filter = ["status", "category", "condition", "needs_attention"]
    search_fields = ["name", "city", "donor__email"]
    exclude = ["pricing_type", "amount"]  # every donated device is free


@admin.register(DevicePhoto)
class DevicePhotoAdmin(admin.ModelAdmin):
    list_display = ["id", "device", "stage", "uploaded_by", "created_at"]
    list_filter = ["stage"]


@admin.register(InspectionLog)
class InspectionLogAdmin(admin.ModelAdmin):
    list_display = ["device", "technician", "result", "created_at"]
    list_filter = ["result"]


@admin.register(Feedback)
class FeedbackAdmin(admin.ModelAdmin):
    list_display = ["device", "user", "rating", "created_at"]
    list_filter = ["rating"]
