from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import BorrowerProfile, TechnicianProfile, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ["-date_joined"]
    list_display = ["email", "full_name", "role", "city", "is_verified", "is_active", "is_staff"]
    list_filter = ["role", "is_active", "is_verified", "is_staff"]
    search_fields = ["email", "full_name", "phone", "city"]
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Personal info", {"fields": ("full_name", "phone", "address", "city", "role")}),
        ("Permissions", {"fields": ("is_active", "is_verified", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("email", "full_name", "role", "password1", "password2", "is_active", "is_staff")}),
    )


@admin.register(BorrowerProfile)
class BorrowerProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "approval_status", "height_cm", "weight_kg", "approved_by", "approved_at"]
    list_filter = ["approval_status"]
    search_fields = ["user__email", "user__full_name"]


@admin.register(TechnicianProfile)
class TechnicianProfileAdmin(admin.ModelAdmin):
    list_display = ["user", "skills", "is_active", "created_at"]
    list_filter = ["is_active"]
    search_fields = ["user__email", "user__full_name", "skills"]
