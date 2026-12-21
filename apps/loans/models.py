"""Models for loan requests, active loans, extensions, and FIFO waiting list."""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q


class LoanRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"
        CANCELLED = "CANCELLED", "Cancelled"

    class PaymentOption(models.TextChoices):
        LOAN = "LOAN", "Pay in Loan"
        FULL = "FULL", "Pay Total Amount at Once"

    borrower = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="loan_requests")
    category = models.ForeignKey("devices.DeviceCategory", on_delete=models.PROTECT, related_name="loan_requests")
    preferred_device = models.ForeignKey(
        "devices.Device",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="loan_requests",
    )
    notes = models.TextField(blank=True)
    payment_option = models.CharField(
        max_length=10,
        choices=PaymentOption.choices,
        default=PaymentOption.LOAN,
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_loan_requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["status", "category", "created_at"]),
        ]

    def __str__(self):
        return f"LoanRequest({self.borrower.email}, {self.category.name}, {self.status})"


class Loan(models.Model):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        EXTENDED = "EXTENDED", "Extended"
        OVERDUE = "OVERDUE", "Overdue"
        RETURNED = "RETURNED", "Returned"
        TRANSFERRED = "TRANSFERRED", "Transferred"

    ACTIVE_STATUSES = [Status.ACTIVE, Status.EXTENDED, Status.OVERDUE]

    device = models.ForeignKey("devices.Device", on_delete=models.PROTECT, related_name="loans")
    borrower = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="loans")
    start_date = models.DateField()
    due_date = models.DateField(db_index=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    extension_count = models.PositiveSmallIntegerField(default=0)
    returned_at = models.DateTimeField(null=True, blank=True)
    reminder_7d_sent = models.BooleanField(default=False)
    reminder_2d_sent = models.BooleanField(default=False)
    reminder_due_sent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["borrower", "status"]),
            models.Index(fields=["status", "due_date"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["device"],
                condition=Q(status__in=["ACTIVE", "EXTENDED", "OVERDUE"]),
                name="unique_active_loan_per_device",
            ),
        ]

    def __str__(self):
        return f"Loan({self.device.name} -> {self.borrower.email}, {self.status})"

    @property
    def is_open(self):
        return self.status in self.ACTIVE_STATUSES


class ExtensionRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="extension_requests")
    reason = models.TextField()
    extra_days = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(90)])
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING, db_index=True)
    review_note = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_extensions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"ExtensionRequest(Loan #{self.loan_id}, +{self.extra_days}d, {self.status})"


class WaitingList(models.Model):
    class Status(models.TextChoices):
        WAITING = "WAITING", "Waiting"
        ASSIGNED = "ASSIGNED", "Assigned (Awaiting Confirmation)"
        FULFILLED = "FULFILLED", "Fulfilled"
        CANCELLED = "CANCELLED", "Cancelled"

    class PaymentOption(models.TextChoices):
        LOAN = "LOAN", "Pay in Loan"
        FULL = "FULL", "Pay Total Amount at Once"

    borrower = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="waiting_list_entries")
    category = models.ForeignKey("devices.DeviceCategory", on_delete=models.PROTECT, related_name="waiting_list_entries")
    specs = models.CharField(max_length=255, blank=True, help_text="Preferred size, capacity, or notes")
    position = models.PositiveIntegerField(default=1, db_index=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.WAITING, db_index=True)
    assigned_device = models.ForeignKey(
        "devices.Device",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="waitlist_assignments",
    )
    assigned_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["category", "position", "created_at"]
        indexes = [
            models.Index(fields=["category", "status", "position"]),
        ]

    def __str__(self):
        return f"WaitList(#{self.position} {self.borrower.email} for {self.category.name})"
