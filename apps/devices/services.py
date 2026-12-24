"""Device lifecycle state machine, image sanitization (EXIF strip), QR generation, and inspection services."""
import io
import logging
import os
import uuid

import qrcode
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from django.urls import reverse
from PIL import Image, ImageOps

from .models import Device, DevicePhoto, InspectionLog

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

# Strict state transition graph — invalid transitions raise InvalidTransitionError
ALLOWED_TRANSITIONS = {
    Device.Status.DONATED: {Device.Status.INSPECTION_PENDING, Device.Status.RETIRED},
    Device.Status.INSPECTION_PENDING: {
        Device.Status.REFURBISHING,
        Device.Status.AVAILABLE,
        Device.Status.RETIRED,
    },
    Device.Status.REFURBISHING: {
        Device.Status.AVAILABLE,
        Device.Status.INSPECTION_PENDING,
        Device.Status.RETIRED,
    },
    Device.Status.AVAILABLE: {
        Device.Status.LENT,
        Device.Status.REINSPECTION,
        Device.Status.RETIRED,
    },
    Device.Status.LENT: {
        Device.Status.RETURNED,
        Device.Status.TRANSFER_PENDING,
        Device.Status.REINSPECTION,
    },
    Device.Status.TRANSFER_PENDING: {
        Device.Status.LENT,  # confirmed direct handover or expired handover returning to A
        Device.Status.RETURNED,  # center handover
        Device.Status.REINSPECTION,  # mandatory re-inspection after 3 transfers
    },
    Device.Status.RETURNED: {
        Device.Status.REINSPECTION,
        Device.Status.RETIRED,
    },
    Device.Status.REINSPECTION: {
        Device.Status.REFURBISHING,
        Device.Status.AVAILABLE,
        Device.Status.RETIRED,
    },
    Device.Status.RETIRED: set(),
}


class InvalidTransitionError(Exception):
    """Raised when an illegal device status transition is attempted."""


def transition_device_status(device: Device, new_status: str, save: bool = True) -> Device:
    """Validate and apply a device lifecycle state transition."""
    current = device.status
    if current == new_status:
        return device
    allowed = ALLOWED_TRANSITIONS.get(current, set())
    if new_status not in allowed:
        raise InvalidTransitionError(
            f"Cannot transition device '{device.name}' from {current} to {new_status}."
        )
    device.status = new_status
    if save:
        device.save(update_fields=["status", "updated_at"])
    return device


def validate_and_strip_exif(uploaded_file) -> ContentFile:
    """
    Validate image type, file size (<= 5 MB), and minimum dimensions.
    Strip EXIF metadata (including GPS location) by re-encoding cleanly.
    """
    if uploaded_file.size > settings.DEVICE_PHOTO_MAX_BYTES:
        raise ValidationError("Each image must be 5 MB or smaller.")

    ext = os.path.splitext(uploaded_file.name or "")[1].lower()
    if ext not in ALLOWED_IMAGE_EXTS:
        raise ValidationError("Allowed image types are JPG, PNG, and WEBP.")

    try:
        img = Image.open(uploaded_file)
        img.load()
    except Exception as exc:
        raise ValidationError("Uploaded file is not a valid image.") from exc

    if img.format not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError("Allowed image formats are JPEG, PNG, and WEBP.")

    width, height = img.size
    if width < settings.DEVICE_PHOTO_MIN_WIDTH or height < settings.DEVICE_PHOTO_MIN_HEIGHT:
        raise ValidationError(
            f"Image is too small ({width}x{height}). Minimum size is "
            f"{settings.DEVICE_PHOTO_MIN_WIDTH}x{settings.DEVICE_PHOTO_MIN_HEIGHT} px."
        )

    # Apply orientation safely, then drop all EXIF / GPS info
    img = ImageOps.exif_transpose(img)
    save_format = "JPEG" if img.format == "JPEG" else ("WEBP" if img.format == "WEBP" else "PNG")
    if save_format == "JPEG" and img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    elif img.mode == "P":
        img = img.convert("RGBA")

    buf = io.BytesIO()
    save_kwargs = {"quality": 88} if save_format in ("JPEG", "WEBP") else {}
    img.save(buf, format=save_format, **save_kwargs)
    buf.seek(0)

    out_ext = ".jpg" if save_format == "JPEG" else (".webp" if save_format == "WEBP" else ".png")
    filename = f"{uuid.uuid4().hex}{out_ext}"
    return ContentFile(buf.getvalue(), name=filename)


def generate_device_qr(device: Device) -> None:
    """Generate and attach a QR code pointing to the device detail URL."""
    path = reverse("devices:detail", kwargs={"pk": device.pk})
    url = f"{settings.SITE_URL.rstrip('/')}{path}"
    device.qr_code.save(f"device_{device.pk}_qr.png", ContentFile(build_qr_png(url)), save=True)


def build_qr_png(url: str) -> bytes:
    """Render a URL as a QR code PNG."""
    qr = qrcode.QRCode(version=1, box_size=8, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#003471", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def save_device_photos(device: Device, files: list, uploaded_by, stage: str) -> list[DevicePhoto]:
    """Validate, EXIF-strip, store up to 5 photos per event, and trigger AI analysis."""
    max_per_event = settings.DEVICE_PHOTO_MAX_PER_EVENT
    if len(files) > max_per_event:
        raise ValidationError(f"You can upload up to {max_per_event} photos at a time.")

    created = []
    for f in files:
        clean_content = validate_and_strip_exif(f)
        photo = DevicePhoto.objects.create(
            device=device,
            image=clean_content,
            uploaded_by=uploaded_by,
            stage=stage,
        )
        created.append(photo)
        # Set primary thumbnail if missing
        if not device.photo:
            device.photo = photo.image
            device.save(update_fields=["photo", "updated_at"])

    # Trigger AI damage check asynchronously (or sync fallback) — never blocks or breaks flow
    from apps.ai_inspection.services import schedule_photo_inspection

    for photo in created:
        try:
            schedule_photo_inspection(photo.pk)
        except Exception as exc:
            logger.warning("Could not schedule AI inspection for photo %s: %s", photo.pk, exc)

    return created


def create_donation(device_form, donor, photo_files: list) -> Device:
    """Create a donated device, transition to INSPECTION_PENDING, generate QR, attach photos, and notify."""
    with transaction.atomic():
        device = device_form.save(commit=False)
        device.donor = donor
        device.city = device.city or donor.city
        device.status = Device.Status.DONATED
        device.save()
        transition_device_status(device, Device.Status.INSPECTION_PENDING)

    # Image storage is an external service: a failure there must not lose the donation
    device.failed_uploads = []
    try:
        generate_device_qr(device)
    except Exception:
        logger.exception("Could not store the QR code for device %s", device.pk)
        device.failed_uploads.append("QR code")

    if photo_files:
        try:
            save_device_photos(device, photo_files, uploaded_by=donor, stage=DevicePhoto.Stage.DONATION)
        except ValidationError:
            raise
        except Exception:
            logger.exception("Could not store photos for device %s", device.pk)
            device.failed_uploads.append("photos")

    from apps.notifications.services import notify_roles

    notify_roles(
        ["ADMIN", "TECHNICIAN"],
        message=f"New donation '{device.name}' ({device.category.name}) is waiting for inspection.",
        notification_type="DONATION",
        email_subject="MobiLoop: New device donation awaiting inspection",
    )
    return device


def record_inspection(
    device: Device,
    technician,
    checklist: dict,
    result: str,
    notes: str = "",
    ai_report=None,
) -> InspectionLog:
    """
    Record a technician inspection checklist.
    ONLY a PASS moves the device to AVAILABLE; FAIL moves to REFURBISHING.
    Clears needs_attention flag when inspected.
    """
    with transaction.atomic():
        device = Device.objects.select_for_update().get(pk=device.pk)
        if device.status not in (
            Device.Status.INSPECTION_PENDING,
            Device.Status.REINSPECTION,
            Device.Status.REFURBISHING,
            Device.Status.RETURNED,
        ):
            raise InvalidTransitionError(
                f"Device '{device.name}' in status {device.status} cannot be inspected right now."
            )

        if device.status == Device.Status.RETURNED:
            transition_device_status(device, Device.Status.REINSPECTION)

        log = InspectionLog.objects.create(
            device=device,
            technician=technician,
            checklist=checklist,
            result=result,
            notes=notes.strip(),
            ai_report=ai_report,
        )

        if result == InspectionLog.Result.PASS:
            transition_device_status(device, Device.Status.AVAILABLE)
            device.needs_attention = False
            device.needs_attention_reason = ""
            # Reset transfer counter after mandatory re-inspection pass
            if device.times_transferred >= settings.DEVICE_MAX_TRANSFERS_BEFORE_REINSPECTION:
                device.times_transferred = 0
            device.save(update_fields=["needs_attention", "needs_attention_reason", "times_transferred", "updated_at"])
        else:
            transition_device_status(device, Device.Status.REFURBISHING)

    # Trigger waiting-list auto-assignment if device just became AVAILABLE
    if result == InspectionLog.Result.PASS:
        try:
            from apps.loans.services import auto_assign_available_device

            auto_assign_available_device(device.pk)
        except Exception as exc:
            logger.warning("Waiting-list auto-assign failed for device %s: %s", device.pk, exc)

    return log
