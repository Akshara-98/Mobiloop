"""Service layer for early device return (CENTER) and direct borrower-to-borrower handover (DIRECT)."""
import hashlib
import hmac
import io
import secrets
from datetime import timedelta

import qrcode
from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.devices.models import Device, DevicePhoto
from apps.devices.services import save_device_photos, transition_device_status
from apps.loans.models import Loan
from apps.loans.services import ensure_borrower_approved
from apps.notifications.services import notify_roles, notify_user

from .models import TransferRequest


class TransferError(Exception):
    """Domain error for transfer / handover flows."""


def _generate_handover_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _hash_handover_code(transfer_id: int, code: str) -> str:
    key = settings.SECRET_KEY.encode("utf-8")
    msg = f"transfer:{transfer_id}:{code.strip()}".encode("utf-8")
    return hmac.new(key, msg, hashlib.sha256).hexdigest()


def _verify_handover_code(transfer_id: int, code: str, stored_hash: str) -> bool:
    if not stored_hash or not code or len(code.strip()) != 6 or not code.strip().isdigit():
        return False
    return hmac.compare_digest(_hash_handover_code(transfer_id, code), stored_hash)


def build_transfer_qr_png_bytes(transfer: TransferRequest) -> bytes:
    path = reverse("transfers:confirm", kwargs={"pk": transfer.pk})
    url = f"{settings.SITE_URL.rstrip('/')}{path}"
    qr = qrcode.QRCode(version=1, box_size=7, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#003471", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def initiate_transfer(
    loan: Loan,
    from_user,
    method: str,
    to_user=None,
    from_checklist: dict | None = None,
    condition_notes: str = "",
    photo_files: list | None = None,
) -> tuple[TransferRequest, str | None]:
    """
    Start a CENTER return or DIRECT handover.
    Returns (transfer, plain_handover_code_or_None). The plain code is never persisted or logged.
    """
    if loan.borrower_id != from_user.id and not from_user.is_admin_role:
        raise TransferError("You can only pass on your own active loan.")
    if not loan.is_open:
        raise TransferError("Only active loans can be passed on.")
    if method not in (TransferRequest.Method.CENTER, TransferRequest.Method.DIRECT):
        raise TransferError("Invalid transfer method.")

    plain_code = None
    with transaction.atomic():
        loan = Loan.objects.select_for_update().select_related("device__category", "borrower").get(pk=loan.pk)
        device = loan.device

        if method == TransferRequest.Method.CENTER:
            transfer = TransferRequest.objects.create(
                loan=loan,
                from_user=loan.borrower,
                method=method,
                status=TransferRequest.Status.CONFIRMED,
                from_checklist=from_checklist or {},
                condition_notes=condition_notes.strip(),
                confirmed_at=timezone.now(),
            )
            loan.status = Loan.Status.RETURNED
            loan.returned_at = timezone.now()
            loan.save(update_fields=["status", "returned_at"])
            transition_device_status(device, Device.Status.RETURNED)
            transition_device_status(device, Device.Status.REINSPECTION)
            notify_roles(
                ["TECHNICIAN", "ADMIN"],
                f"Early return (CENTER): '{device.name}' returned by {loan.borrower.full_name} for re-inspection.",
                notification_type="TRANSFER_CENTER",
            )
        else:
            if not to_user:
                raise TransferError("Please choose the receiving borrower for direct handover.")
            if to_user.id == loan.borrower_id:
                raise TransferError("Cannot transfer a device to yourself.")
            try:
                ensure_borrower_approved(to_user)
            except Exception as exc:
                raise TransferError(str(exc)) from exc

            plain_code = _generate_handover_code()
            expires_at = timezone.now() + timedelta(hours=settings.TRANSFER_EXPIRY_HOURS)
            transition_device_status(device, Device.Status.TRANSFER_PENDING)
            transfer = TransferRequest.objects.create(
                loan=loan,
                from_user=loan.borrower,
                to_user=to_user,
                method=method,
                status=TransferRequest.Status.PENDING_CONFIRMATION,
                expires_at=expires_at,
                from_checklist=from_checklist or {},
                condition_notes=condition_notes.strip(),
            )
            transfer.otp_code_hash = _hash_handover_code(transfer.pk, plain_code)
            transfer.save(update_fields=["otp_code_hash"])

            notify_user(
                to_user,
                f"{loan.borrower.full_name} wants to hand over '{device.name}' to you directly! "
                f"Confirm within {settings.TRANSFER_EXPIRY_HOURS} hours by scanning the QR or entering the handover code.",
                notification_type="TRANSFER_INITIATED",
                email_subject="MobiLoop: Direct handover ready for confirmation",
            )

    if photo_files:
        save_device_photos(loan.device, photo_files, uploaded_by=from_user, stage=DevicePhoto.Stage.HANDOVER)

    return transfer, plain_code


def confirm_direct_handover(
    transfer: TransferRequest,
    to_user,
    code: str,
    to_checklist: dict | None = None,
    condition_notes: str = "",
    photo_files: list | None = None,
) -> Loan:
    """
    Atomically confirm a DIRECT handover:
    - verifies approved recipient, expiry, and constant-time handover code
    - marks Loan A TRANSFERRED, creates Loan B, increments times_transferred
    - flags device for mandatory re-inspection after 3 transfers
    """
    if transfer.method != TransferRequest.Method.DIRECT:
        raise TransferError("Only direct handovers require code confirmation.")
    if transfer.to_user_id != to_user.id and not to_user.is_admin_role:
        raise TransferError("Only the designated receiving borrower can confirm this handover.")
    if transfer.status != TransferRequest.Status.PENDING_CONFIRMATION:
        raise TransferError(f"This handover cannot be confirmed (status: {transfer.get_status_display()}).")
    if transfer.expires_at and transfer.expires_at <= timezone.now():
        raise TransferError("This handover code has expired. The device remains with the current borrower.")

    try:
        ensure_borrower_approved(to_user)
    except Exception as exc:
        raise TransferError(str(exc)) from exc

    if not _verify_handover_code(transfer.pk, code, transfer.otp_code_hash):
        raise TransferError("Invalid 6-digit handover code. Please check with the current borrower.")

    today = timezone.localdate()
    with transaction.atomic():
        transfer = TransferRequest.objects.select_for_update().select_related(
            "loan__device__category", "from_user", "to_user"
        ).get(pk=transfer.pk)
        old_loan = transfer.loan
        device = old_loan.device

        # Close old loan as TRANSFERRED
        old_loan.status = Loan.Status.TRANSFERRED
        old_loan.returned_at = timezone.now()
        old_loan.save(update_fields=["status", "returned_at"])

        # Start new loan for Borrower B
        new_due = today + timedelta(days=device.category.default_loan_days)
        new_loan = Loan.objects.create(
            device=device,
            borrower=transfer.to_user,
            start_date=today,
            due_date=new_due,
            status=Loan.Status.ACTIVE,
        )

        # Update device transfer counter and status
        device.times_transferred += 1
        flagged = False
        if device.times_transferred >= settings.DEVICE_MAX_TRANSFERS_BEFORE_REINSPECTION:
            device.needs_attention = True
            device.needs_attention_reason = (
                f"Mandatory re-inspection required after {device.times_transferred} direct transfers."
            )
            flagged = True
        transition_device_status(device, Device.Status.LENT, save=False)
        device.save(update_fields=["status", "times_transferred", "needs_attention", "needs_attention_reason", "updated_at"])

        # Finalize transfer record
        transfer.status = TransferRequest.Status.CONFIRMED
        transfer.to_checklist = to_checklist or {}
        if condition_notes:
            transfer.condition_notes = f"{transfer.condition_notes}\n[Recipient] {condition_notes.strip()}".strip()
        transfer.confirmed_at = timezone.now()
        transfer.otp_code_hash = ""  # Clear used hash
        transfer.save(update_fields=["status", "to_checklist", "condition_notes", "confirmed_at", "otp_code_hash"])

    if photo_files:
        save_device_photos(device, photo_files, uploaded_by=to_user, stage=DevicePhoto.Stage.HANDOVER)

    notify_user(
        transfer.from_user,
        f"Handover confirmed! '{device.name}' has been transferred to {transfer.to_user.full_name}. Thank you for passing it on!",
        notification_type="TRANSFER_CONFIRMED",
    )
    notify_user(
        transfer.to_user,
        f"Welcome! '{device.name}' is now loaned to you until {new_due.isoformat()}.",
        notification_type="TRANSFER_CONFIRMED",
    )
    if flagged:
        notify_roles(
            ["TECHNICIAN", "ADMIN"],
            f"'{device.name}' reached {device.times_transferred} transfers and is flagged for mandatory re-inspection.",
            notification_type="MANDATORY_REINSPECTION",
        )
    return new_loan


def expire_stale_transfers() -> int:
    """Expire unconfirmed direct handovers past 48h; device stays LENT with Borrower A."""
    now = timezone.now()
    stale = list(
        TransferRequest.objects.filter(
            method=TransferRequest.Method.DIRECT,
            status=TransferRequest.Status.PENDING_CONFIRMATION,
            expires_at__lte=now,
        ).select_related("loan__device", "from_user", "to_user")
    )
    count = 0
    for tr in stale:
        with transaction.atomic():
            tr.status = TransferRequest.Status.EXPIRED
            tr.otp_code_hash = ""
            tr.save(update_fields=["status", "otp_code_hash"])
            device = tr.loan.device
            if device.status == Device.Status.TRANSFER_PENDING:
                transition_device_status(device, Device.Status.LENT)
        notify_user(
            tr.from_user,
            f"Your direct handover offer for '{tr.loan.device.name}' expired after {settings.TRANSFER_EXPIRY_HOURS} hours. The device remains on your loan.",
            notification_type="TRANSFER_EXPIRED",
        )
        count += 1
    return count
