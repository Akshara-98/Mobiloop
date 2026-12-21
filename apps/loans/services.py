"""Business logic for loans, atomic booking, reminders, extensions, and FIFO waiting list."""
import logging
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from apps.devices.models import Device, DevicePhoto
from apps.devices.services import save_device_photos, transition_device_status
from apps.notifications.services import notify_roles, notify_user

from .models import ExtensionRequest, Loan, LoanRequest, WaitingList

logger = logging.getLogger(__name__)


class LoanError(Exception):
    """Domain error for loan and waiting-list operations."""


def ensure_borrower_approved(user) -> None:
    """Borrower approval is no longer required; all borrowers may request loans directly."""
    return None


def create_loan_atomic(device_id: int, borrower, approved_by=None) -> Loan:
    """Atomically lend an AVAILABLE device using select_for_update to prevent double booking."""
    ensure_borrower_approved(borrower)
    today = timezone.localdate()

    with transaction.atomic():
        device = Device.objects.select_for_update().select_related("category").get(pk=device_id)
        if device.status != Device.Status.AVAILABLE:
            raise LoanError(f"'{device.name}' is currently not available for borrowing (status: {device.get_status_display()}).")

        if Loan.objects.filter(device=device, status__in=Loan.ACTIVE_STATUSES).exists():
            raise LoanError(f"'{device.name}' already has an active loan.")

        due_date = today + timedelta(days=device.category.default_loan_days)
        loan = Loan.objects.create(
            device=device,
            borrower=borrower,
            start_date=today,
            due_date=due_date,
            status=Loan.Status.ACTIVE,
        )
        transition_device_status(device, Device.Status.LENT)

    notify_user(
        borrower,
        f"Your loan for '{device.name}' is active! Due date: {due_date.isoformat()}.",
        notification_type="LOAN_ACTIVE",
        email_subject="MobiLoop: Your device loan is active",
    )
    return loan


def submit_loan_request(
    borrower,
    device: Device | None = None,
    category=None,
    notes: str = "",
    payment_option: str = LoanRequest.PaymentOption.LOAN,
) -> LoanRequest:
    ensure_borrower_approved(borrower)
    if device:
        category = device.category
    if not category:
        raise LoanError("Please select a device or category.")
    if payment_option not in (LoanRequest.PaymentOption.LOAN, LoanRequest.PaymentOption.FULL):
        payment_option = LoanRequest.PaymentOption.LOAN

    req = LoanRequest.objects.create(
        borrower=borrower,
        category=category,
        preferred_device=device,
        notes=notes.strip(),
        payment_option=payment_option,
        status=LoanRequest.Status.PENDING,
    )
    notify_roles(
        ["ADMIN"],
        f"{borrower.full_name} requested a loan for {device.name if device else category.name}.",
        notification_type="LOAN_REQUEST",
        email_subject="MobiLoop: New loan request pending approval",
    )
    return req


def approve_loan_request(loan_request: LoanRequest, admin_user) -> Loan:
    if loan_request.status != LoanRequest.Status.PENDING:
        raise LoanError("This loan request has already been processed.")

    with transaction.atomic():
        device = loan_request.preferred_device
        if not device or device.status != Device.Status.AVAILABLE:
            device = (
                Device.objects.select_for_update()
                .filter(category=loan_request.category, status=Device.Status.AVAILABLE)
                .first()
            )
        if not device:
            raise LoanError("No available device in this category right now. Move the borrower to the waiting list.")

        loan = create_loan_atomic(device.pk, loan_request.borrower, approved_by=admin_user)
        loan_request.status = LoanRequest.Status.APPROVED
        loan_request.reviewed_by = admin_user
        loan_request.save(update_fields=["status", "reviewed_by", "updated_at"])
    return loan


def return_loan(loan: Loan, actor, photo_files: list | None = None) -> Loan:
    """Return an active loan and move the device into REINSPECTION."""
    if not loan.is_open:
        raise LoanError("This loan is already closed.")

    with transaction.atomic():
        loan = Loan.objects.select_for_update().select_related("device").get(pk=loan.pk)
        loan.status = Loan.Status.RETURNED
        loan.returned_at = timezone.now()
        loan.save(update_fields=["status", "returned_at"])

        device = loan.device
        transition_device_status(device, Device.Status.RETURNED)
        transition_device_status(device, Device.Status.REINSPECTION)

    if photo_files:
        save_device_photos(loan.device, photo_files, uploaded_by=actor, stage=DevicePhoto.Stage.RETURN)

    notify_roles(
        ["TECHNICIAN", "ADMIN"],
        f"'{loan.device.name}' has been returned by {loan.borrower.full_name} and needs re-inspection.",
        notification_type="DEVICE_RETURNED",
        email_subject="MobiLoop: Device returned for re-inspection",
    )
    return loan


def submit_extension_request(loan: Loan, reason: str, extra_days: int) -> ExtensionRequest:
    if not loan.is_open:
        raise LoanError("Only active or overdue loans can be extended.")
    if loan.extension_count >= loan.device.category.max_extensions:
        raise LoanError(
            f"Maximum extensions ({loan.device.category.max_extensions}) already reached for this device category."
        )

    waiting_count = WaitingList.objects.filter(
        category=loan.device.category,
        status=WaitingList.Status.WAITING,
    ).count()

    if waiting_count > 0:
        req = ExtensionRequest.objects.create(
            loan=loan,
            reason=reason.strip(),
            extra_days=extra_days,
            status=ExtensionRequest.Status.REJECTED,
            review_note="Auto-denied because another borrower is currently on the waiting list for this category.",
            reviewed_at=timezone.now(),
        )
        notify_user(
            loan.borrower,
            f"Your extension request for '{loan.device.name}' was auto-denied because {waiting_count} borrower(s) are waiting for this device type.",
            notification_type="EXTENSION_DENIED",
        )
        raise LoanError(
            "Extension auto-denied because another borrower is on the waiting list for this category. "
            "Consider passing it on early if you no longer need it."
        )

    req = ExtensionRequest.objects.create(
        loan=loan,
        reason=reason.strip(),
        extra_days=extra_days,
        status=ExtensionRequest.Status.PENDING,
    )
    notify_roles(
        ["ADMIN"],
        f"Extension request (+{extra_days} days) from {loan.borrower.full_name} for '{loan.device.name}'.",
        notification_type="EXTENSION_REQUEST",
    )
    return req


def review_extension_request(ext_req: ExtensionRequest, reviewer, approve: bool, note: str = "") -> ExtensionRequest:
    if ext_req.status != ExtensionRequest.Status.PENDING:
        raise LoanError("This extension request has already been reviewed.")

    with transaction.atomic():
        ext_req = ExtensionRequest.objects.select_for_update().select_related("loan__device__category", "loan__borrower").get(pk=ext_req.pk)
        loan = ext_req.loan
        ext_req.reviewed_by = reviewer
        ext_req.review_note = note.strip()
        ext_req.reviewed_at = timezone.now()

        if approve:
            if loan.extension_count >= loan.device.category.max_extensions:
                raise LoanError("Maximum extensions already reached.")
            ext_req.status = ExtensionRequest.Status.APPROVED
            loan.due_date = loan.due_date + timedelta(days=ext_req.extra_days)
            loan.status = Loan.Status.EXTENDED
            loan.extension_count += 1
            # Reset reminders for the new due date
            loan.reminder_7d_sent = False
            loan.reminder_2d_sent = False
            loan.reminder_due_sent = False
            loan.save(
                update_fields=[
                    "due_date",
                    "status",
                    "extension_count",
                    "reminder_7d_sent",
                    "reminder_2d_sent",
                    "reminder_due_sent",
                ]
            )
            notify_user(
                loan.borrower,
                f"Your extension for '{loan.device.name}' was approved! New due date: {loan.due_date.isoformat()}.",
                notification_type="EXTENSION_APPROVED",
            )
        else:
            ext_req.status = ExtensionRequest.Status.REJECTED
            notify_user(
                loan.borrower,
                f"Your extension request for '{loan.device.name}' was declined. {note}".strip(),
                notification_type="EXTENSION_DENIED",
            )
        ext_req.save(update_fields=["status", "review_note", "reviewed_by", "reviewed_at"])
    return ext_req


def join_waiting_list(borrower, category, specs: str = "") -> WaitingList:
    ensure_borrower_approved(borrower)
    existing = WaitingList.objects.filter(
        borrower=borrower,
        category=category,
        status__in=[WaitingList.Status.WAITING, WaitingList.Status.ASSIGNED],
    ).first()
    if existing:
        raise LoanError(f"You are already on the waiting list for {category.name} (position #{existing.position}).")

    with transaction.atomic():
        max_pos = WaitingList.objects.filter(category=category).aggregate(m=Max("position"))["m"] or 0
        entry = WaitingList.objects.create(
            borrower=borrower,
            category=category,
            specs=specs.strip(),
            position=max_pos + 1,
            status=WaitingList.Status.WAITING,
        )

    # Notify current borrowers if no stock is available so they can offer early handover
    available_exists = Device.objects.filter(category=category, status=Device.Status.AVAILABLE).exists()
    if not available_exists:
        active_loans = Loan.objects.filter(
            device__category=category,
            status__in=Loan.ACTIVE_STATUSES,
        ).select_related("borrower", "device")
        for loan in active_loans:
            if loan.borrower_id != borrower.id:
                notify_user(
                    loan.borrower,
                    f"Someone needs a {category.name} right now. Pass on '{loan.device.name}' early if you no longer need it!",
                    notification_type="PASS_ON_REQUEST",
                    email_subject=f"MobiLoop: Someone needs a {category.name}",
                )
    return entry


def auto_assign_available_device(device_id: int) -> WaitingList | None:
    """Assign an AVAILABLE device to the first waiting borrower (48h window to confirm)."""
    with transaction.atomic():
        device = Device.objects.select_for_update().select_related("category").get(pk=device_id)
        if device.status != Device.Status.AVAILABLE:
            return None

        entry = (
            WaitingList.objects.select_for_update()
            .filter(category=device.category, status=WaitingList.Status.WAITING)
            .order_by("position", "created_at")
            .select_related("borrower")
            .first()
        )
        if not entry:
            return None

        now = timezone.now()
        entry.status = WaitingList.Status.ASSIGNED
        entry.assigned_device = device
        entry.assigned_at = now
        entry.expires_at = now + timedelta(hours=settings.WAITLIST_CONFIRM_HOURS)
        entry.save(update_fields=["status", "assigned_device", "assigned_at", "expires_at"])

    notify_user(
        entry.borrower,
        f"Good news! '{device.name}' is available and reserved for you for {settings.WAITLIST_CONFIRM_HOURS} hours. "
        f"Confirm on your Waiting List page before it moves to the next person.",
        notification_type="WAITLIST_ASSIGNED",
        email_subject="MobiLoop: A device is ready for you!",
    )
    return entry


def confirm_waiting_assignment(entry: WaitingList, borrower) -> Loan:
    if entry.borrower_id != borrower.id:
        raise LoanError("You can only confirm your own waiting list reservation.")
    if entry.status != WaitingList.Status.ASSIGNED or not entry.assigned_device:
        raise LoanError("This waiting list entry does not have an active device reservation.")
    if entry.expires_at and entry.expires_at <= timezone.now():
        raise LoanError("This reservation has expired and will be passed to the next person.")

    with transaction.atomic():
        loan = create_loan_atomic(entry.assigned_device_id, borrower)
        entry.status = WaitingList.Status.FULFILLED
        entry.save(update_fields=["status"])
    return loan


def expire_stale_waiting_assignments() -> int:
    """Cancel expired ASSIGNED waiting-list offers and re-offer the device to the next person."""
    now = timezone.now()
    stale = list(
        WaitingList.objects.filter(status=WaitingList.Status.ASSIGNED, expires_at__lte=now).select_related(
            "assigned_device", "borrower"
        )
    )
    count = 0
    for entry in stale:
        device = entry.assigned_device
        entry.status = WaitingList.Status.CANCELLED
        entry.assigned_device = None
        entry.save(update_fields=["status", "assigned_device"])
        notify_user(
            entry.borrower,
            "Your 48-hour waiting-list reservation expired and was offered to the next borrower.",
            notification_type="WAITLIST_EXPIRED",
        )
        if device and device.status == Device.Status.AVAILABLE:
            auto_assign_available_device(device.pk)
        count += 1
    return count


def run_loan_reminders() -> dict:
    """Send 7-day, 2-day, due-date, and daily overdue reminders; mark overdue loans."""
    today = timezone.localdate()
    stats = {"7d": 0, "2d": 0, "due": 0, "overdue": 0}

    open_loans = Loan.objects.filter(status__in=Loan.ACTIVE_STATUSES).select_related("borrower", "device")
    for loan in open_loans:
        days_left = (loan.due_date - today).days

        if days_left == 7 and not loan.reminder_7d_sent:
            notify_user(
                loan.borrower,
                f"Reminder: '{loan.device.name}' is due back in 7 days ({loan.due_date.isoformat()}).",
                notification_type="REMINDER_7D",
            )
            loan.reminder_7d_sent = True
            loan.save(update_fields=["reminder_7d_sent"])
            stats["7d"] += 1

        elif days_left == 2 and not loan.reminder_2d_sent:
            notify_user(
                loan.borrower,
                f"Reminder: '{loan.device.name}' is due back in 2 days ({loan.due_date.isoformat()}).",
                notification_type="REMINDER_2D",
            )
            loan.reminder_2d_sent = True
            loan.save(update_fields=["reminder_2d_sent"])
            stats["2d"] += 1

        elif days_left == 0 and not loan.reminder_due_sent:
            notify_user(
                loan.borrower,
                f"Today is the return due date for '{loan.device.name}'. Please return or request an extension.",
                notification_type="REMINDER_DUE",
            )
            loan.reminder_due_sent = True
            loan.save(update_fields=["reminder_due_sent"])
            stats["due"] += 1

        elif days_left < 0:
            if loan.status != Loan.Status.OVERDUE:
                loan.status = Loan.Status.OVERDUE
                loan.save(update_fields=["status"])
            notify_user(
                loan.borrower,
                f"OVERDUE: '{loan.device.name}' was due on {loan.due_date.isoformat()}. Please arrange return right away.",
                notification_type="REMINDER_OVERDUE",
            )
            notify_roles(
                ["ADMIN"],
                f"Overdue loan alert: '{loan.device.name}' borrowed by {loan.borrower.full_name} (due {loan.due_date.isoformat()}).",
                notification_type="ADMIN_OVERDUE_ALERT",
                send_email=False,
            )
            stats["overdue"] += 1

    return stats
