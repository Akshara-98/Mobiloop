"""AI damage inspection report model (advisory suggestions only)."""
from django.conf import settings
from django.db import models


class AIDamageReport(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        DONE = "DONE", "Completed"
        FAILED = "FAILED", "Failed"

    class TechnicianDecision(models.TextChoices):
        NONE = "NONE", "Not Reviewed"
        CONFIRMED = "CONFIRMED", "Confirmed"
        OVERRIDDEN = "OVERRIDDEN", "Overridden"

    device_photo = models.OneToOneField(
        "devices.DevicePhoto",
        on_delete=models.CASCADE,
        related_name="ai_report",
    )
    model_version = models.CharField(max_length=60, default="unknown")
    predicted_label = models.CharField(max_length=40, blank=True, db_index=True)
    confidence = models.FloatField(null=True, blank=True)
    is_uncertain = models.BooleanField(default=False, db_index=True)
    probabilities = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=15, choices=Status.choices, default=Status.PENDING, db_index=True)
    error_message = models.CharField(max_length=255, blank=True)
    technician_decision = models.CharField(
        max_length=20,
        choices=TechnicianDecision.choices,
        default=TechnicianDecision.NONE,
        db_index=True,
    )
    technician_notes = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_ai_reports",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "predicted_label"]),
            models.Index(fields=["technician_decision", "created_at"]),
        ]

    def __str__(self):
        return f"AIDamageReport(Photo #{self.device_photo_id}: {self.predicted_label or self.status})"
