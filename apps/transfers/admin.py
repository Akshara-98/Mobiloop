from django.contrib import admin

from .models import TransferRequest


@admin.register(TransferRequest)
class TransferRequestAdmin(admin.ModelAdmin):
    list_display = ["id", "loan", "from_user", "to_user", "method", "status", "expires_at", "confirmed_at"]
    list_filter = ["method", "status"]
