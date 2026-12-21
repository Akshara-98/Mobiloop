"""Models for early device return and direct borrower-to-borrower handover."""
from django.conf import settings
from django.db import models


class TransferRequest(models.Model):
    class Method(models.TextChoices):
        CENTER = "CENTER", "Via Refurbishing Center"
        DIRECT = "DIRECT", "Direct Handover to Next Borrower"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open (Ready to Pass On)"
        PENDING_CONFIRMATION = "PENDING_CONFIRMATION", "Pending Handover Confirmation"
        CONFIRMED = "CONFIRMED", "Confirmed"
        EXPIRED = "EXPIRED", "Expired"
        CANCELLED = "CANCELLED", "Cancelled"

    loan = models.ForeignKey("loans.Loan", on_delete=models.CASCADE, related_name="transfers")
    from_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="transfers_sent",
    )
    to_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="transfers_received",
    )
    method = models.CharField(max_length=15, choices=Method.choices, default=Method.DIRECT)
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.OPEN, db_index=True)
    otp_code_hash = models.CharField(max_length=128, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    from_checklist = models.JSONField(default=dict, blank=True)
    to_checklist = models.JSONField(default=dict, blank=True)
    condition_notes = models.TextField(blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "expires_at"]),
            models.Index(fields=["from_user", "status"]),
            models.Index(fields=["to_user", "status"]),
        ]

    def __str__(self):
        return f"Transfer(#{self.pk} {self.method} {self.status})"
