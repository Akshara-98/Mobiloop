from django.contrib import admin

from .models import ExtensionRequest, Loan, LoanRequest, WaitingList


@admin.register(LoanRequest)
class LoanRequestAdmin(admin.ModelAdmin):
    list_display = ["id", "borrower", "category", "preferred_device", "status", "created_at"]
    list_filter = ["status", "category"]


@admin.register(Loan)
class LoanAdmin(admin.ModelAdmin):
    list_display = ["id", "device", "borrower", "start_date", "due_date", "status", "extension_count"]
    list_filter = ["status"]
    search_fields = ["device__name", "borrower__email"]


@admin.register(ExtensionRequest)
class ExtensionRequestAdmin(admin.ModelAdmin):
    list_display = ["id", "loan", "extra_days", "status", "reviewed_by", "created_at"]
    list_filter = ["status"]


@admin.register(WaitingList)
class WaitingListAdmin(admin.ModelAdmin):
    list_display = ["id", "category", "position", "borrower", "status", "assigned_device", "expires_at"]
    list_filter = ["status", "category"]
