"""Tests for device lifecycle transitions, EXIF stripping, QR generation, and inspection rules."""
import io

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image

from apps.accounts.models import User

from .models import Device, DeviceCategory, InspectionLog
from .services import (
    InvalidTransitionError,
    generate_device_qr,
    record_inspection,
    transition_device_status,
    validate_and_strip_exif,
)


def make_test_image(size=(300, 300), fmt="JPEG", with_exif=False):
    img = Image.new("RGB", size, color=(40, 80, 120))
    buf = io.BytesIO()
    if with_exif and fmt == "JPEG":
        exif = img.getexif()
        exif[270] = "PrivateGPSNote"
        img.save(buf, format=fmt, exif=exif.tobytes())
    else:
        img.save(buf, format=fmt)
    buf.seek(0)
    ext = "jpg" if fmt == "JPEG" else fmt.lower()
    return SimpleUploadedFile(f"test.{ext}", buf.read(), content_type=f"image/{ext}")


class DeviceServicesTests(TestCase):
    def setUp(self):
        self.cat = DeviceCategory.objects.create(name="Wheelchairs", slug="wheelchairs", default_loan_days=30, max_extensions=2)
        self.donor = User.objects.create_user(email="d@example.com", full_name="Donor", role=User.Role.DONOR, is_active=True, is_verified=True)
        self.tech = User.objects.create_user(email="t@example.com", full_name="Tech", role=User.Role.TECHNICIAN, is_active=True, is_verified=True)
        self.device = Device.objects.create(category=self.cat, donor=self.donor, name="Chair A", status=Device.Status.DONATED)

    def test_valid_and_invalid_transitions(self):
        transition_device_status(self.device, Device.Status.INSPECTION_PENDING)
        self.assertEqual(self.device.status, Device.Status.INSPECTION_PENDING)

        # Cannot jump directly to LENT from INSPECTION_PENDING
        with self.assertRaises(InvalidTransitionError):
            transition_device_status(self.device, Device.Status.LENT)

    def test_inspection_pass_and_fail_rules(self):
        transition_device_status(self.device, Device.Status.INSPECTION_PENDING)
        log_fail = record_inspection(self.device, self.tech, {"frame_ok": False}, InspectionLog.Result.FAIL, "Needs brake pad")
        self.device.refresh_from_db()
        self.assertEqual(log_fail.result, InspectionLog.Result.FAIL)
        self.assertEqual(self.device.status, Device.Status.REFURBISHING)

        record_inspection(self.device, self.tech, {"frame_ok": True, "brakes_checked": True}, InspectionLog.Result.PASS, "All good")
        self.device.refresh_from_db()
        self.assertEqual(self.device.status, Device.Status.AVAILABLE)

    def test_qr_generation(self):
        generate_device_qr(self.device)
        self.assertTrue(bool(self.device.qr_code.name))

    def test_exif_stripping_and_validation(self):
        uploaded = make_test_image(size=(300, 300), fmt="JPEG", with_exif=True)
        clean = validate_and_strip_exif(uploaded)
        img = Image.open(clean)
        self.assertEqual(len(img.getexif()), 0)

        tiny = make_test_image(size=(50, 50), fmt="JPEG")
        with self.assertRaises(ValidationError):
            validate_and_strip_exif(tiny)
