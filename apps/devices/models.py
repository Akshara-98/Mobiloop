"""Models for assistive device categories, devices, photos, inspections, and feedback."""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class DeviceCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=110, unique=True)
    description = models.TextField(blank=True)
    default_loan_days = models.PositiveSmallIntegerField(default=30, validators=[MinValueValidator(1), MaxValueValidator(365)])
    max_extensions = models.PositiveSmallIntegerField(default=2, validators=[MaxValueValidator(10)])
    icon = models.CharField(max_length=50, default="bi-heart-pulse", help_text="Bootstrap icon class")

    class Meta:
        verbose_name_plural = "Device categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Device(models.Model):
    class Status(models.TextChoices):
        DONATED = "DONATED", "Donated"
        INSPECTION_PENDING = "INSPECTION_PENDING", "Inspection Pending"
        REFURBISHING = "REFURBISHING", "Refurbishing"
        AVAILABLE = "AVAILABLE", "Available"
        LENT = "LENT", "Lent"
        TRANSFER_PENDING = "TRANSFER_PENDING", "Transfer Pending"
        RETURNED = "RETURNED", "Returned"
        REINSPECTION = "REINSPECTION", "Re-inspection"
        RETIRED = "RETIRED", "Retired"

    class Condition(models.TextChoices):
        EXCELLENT = "EXCELLENT", "Excellent"
        GOOD = "GOOD", "Good"
        FAIR = "FAIR", "Fair"
        NEEDS_REPAIR = "NEEDS_REPAIR", "Needs Repair"

    class Size(models.TextChoices):
        SMALL = "SMALL", "Small / Pediatric"
        MEDIUM = "MEDIUM", "Medium / Standard"
        LARGE = "LARGE", "Large / Heavy Duty"
        ADJUSTABLE = "ADJUSTABLE", "Adjustable / Universal"

    class PricingType(models.TextChoices):
        FREE = "FREE", "Free"
        PAID = "PAID", "Paid (Money to Pay)"

    category = models.ForeignKey(DeviceCategory, on_delete=models.PROTECT, related_name="devices")
    donor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="donated_devices")
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    condition = models.CharField(max_length=20, choices=Condition.choices, default=Condition.GOOD)
    size = models.CharField(max_length=20, choices=Size.choices, default=Size.MEDIUM)
    weight_capacity_kg = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    height_min_cm = models.PositiveSmallIntegerField(null=True, blank=True)
    height_max_cm = models.PositiveSmallIntegerField(null=True, blank=True)
    city = models.CharField(max_length=100, blank=True, db_index=True)
    pricing_type = models.CharField(
        max_length=10,
        choices=PricingType.choices,
        default=PricingType.FREE,
        db_index=True,
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    photo = models.ImageField(upload_to="devices/main/", blank=True, null=True)
    qr_code = models.ImageField(upload_to="devices/qr/", blank=True, null=True)
    status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.DONATED,
        db_index=True,
    )
    times_transferred = models.PositiveSmallIntegerField(default=0)
    needs_attention = models.BooleanField(default=False, db_index=True)
    needs_attention_reason = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["category", "status"]),
            models.Index(fields=["status", "city"]),
            models.Index(fields=["needs_attention", "status"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.get_status_display()})"


class DevicePhoto(models.Model):
    class Stage(models.TextChoices):
        DONATION = "DONATION", "Donation"
        RETURN = "RETURN", "Return"
        HANDOVER = "HANDOVER", "Handover"
        INSPECTION = "INSPECTION", "Inspection"

    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to="devices/photos/")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="uploaded_device_photos",
    )
    stage = models.CharField(max_length=20, choices=Stage.choices, default=Stage.DONATION, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["device", "stage", "created_at"]),
        ]

    def __str__(self):
        return f"Photo #{self.pk} for {self.device.name} ({self.stage})"


class InspectionLog(models.Model):
    class Result(models.TextChoices):
        PASS = "PASS", "Pass"
        FAIL = "FAIL", "Fail"

    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="inspections")
    technician = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="inspections_performed",
    )
    checklist = models.JSONField(default=dict)
    result = models.CharField(max_length=10, choices=Result.choices)
    notes = models.TextField(blank=True)
    ai_report = models.ForeignKey(
        "ai_inspection.AIDamageReport",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="inspection_logs",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Inspection({self.device.name}, {self.result})"


class Feedback(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="feedbacks")
    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="feedbacks")
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "device"], name="unique_feedback_per_user_device"),
        ]

    def __str__(self):
        return f"Feedback({self.device.name}, {self.rating}/5)"
