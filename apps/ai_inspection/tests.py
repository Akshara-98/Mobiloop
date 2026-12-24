"""Tests for AI damage inspection preprocessing, thresholds, failure handling, permissions, and safety."""
import io
from unittest.mock import patch

import numpy as np
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse
from PIL import Image

from apps.accounts.models import User
from apps.devices.models import Device, DeviceCategory, DevicePhoto

from .models import AIDamageReport
from .services import analyze_device_photo, preprocess_image


def _jpeg_upload(name="p.jpg"):
    img = Image.new("RGB", (260, 260), color=(120, 60, 30))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    buf.seek(0)
    return SimpleUploadedFile(name, buf.read(), content_type="image/jpeg")


class AIInspectionTests(TestCase):
    def setUp(self):
        self.cat = DeviceCategory.objects.get_or_create(slug="wheelchairs", defaults={"name": "Wheelchairs"})[0]
        self.donor = User.objects.create_user(email="d@ai.com", full_name="Donor", role=User.Role.DONOR, is_active=True, is_verified=True)
        self.tech = User.objects.create_user(email="t@ai.com", full_name="Tech", role=User.Role.TECHNICIAN, is_active=True, is_verified=True)
        self.admin = User.objects.create_user(email="a@ai.com", full_name="Admin", role=User.Role.ADMIN, is_active=True, is_verified=True)
        self.device = Device.objects.create(category=self.cat, donor=self.donor, name="Chair AI", status=Device.Status.LENT)
        self.photo = DevicePhoto.objects.create(device=self.device, image=_jpeg_upload(), uploaded_by=self.donor, stage=DevicePhoto.Stage.RETURN)

    def test_preprocess_shape_and_dtype(self):
        arr = preprocess_image(_jpeg_upload(), input_size=224)
        self.assertEqual(arr.shape, (1, 3, 224, 224))
        self.assertEqual(arr.dtype, np.float32)

    @patch("apps.ai_inspection.services.predict_image")
    def test_high_confidence_damaged_flags_needs_attention_without_changing_status(self, mock_pred):
        mock_pred.return_value = {
            "model_version": "test-v1",
            "predicted_label": "DAMAGED",
            "confidence": 0.91,
            "probabilities": {"GOOD": 0.09, "DAMAGED": 0.91},
            "is_uncertain": False,
        }
        report = analyze_device_photo(self.photo.pk)
        self.device.refresh_from_db()
        self.assertEqual(report.status, AIDamageReport.Status.DONE)
        self.assertEqual(report.predicted_label, "DAMAGED")
        self.assertTrue(self.device.needs_attention)
        # CRITICAL: AI never auto-changes device status
        self.assertEqual(self.device.status, Device.Status.LENT)

    @patch("apps.ai_inspection.services.predict_image")
    def test_low_confidence_marked_uncertain(self, mock_pred):
        mock_pred.return_value = {
            "model_version": "test-v1",
            "predicted_label": "GOOD",
            "confidence": 0.52,
            "probabilities": {"GOOD": 0.52, "DAMAGED": 0.48},
            "is_uncertain": True,
        }
        report = analyze_device_photo(self.photo.pk)
        self.assertTrue(report.is_uncertain)

    @patch("apps.ai_inspection.services.predict_image", side_effect=RuntimeError("Model missing"))
    def test_failure_handling_marks_failed_and_keeps_status(self, _):
        report = analyze_device_photo(self.photo.pk)
        self.device.refresh_from_db()
        self.assertEqual(report.status, AIDamageReport.Status.FAILED)
        self.assertEqual(self.device.status, Device.Status.LENT)

    def test_permissions_only_tech_and_admin_see_ai_reports(self):
        client = Client()
        client.force_login(self.donor)
        self.assertEqual(client.get(reverse("api-ai-report-list")).status_code, 403)
        self.assertEqual(client.get(reverse("ai_inspection:admin_stats")).status_code, 403)

        client.force_login(self.tech)
        self.assertEqual(client.get(reverse("api-ai-report-list")).status_code, 200)
        self.assertEqual(client.get(reverse("ai_inspection:admin_stats")).status_code, 403)

        client.force_login(self.admin)
        self.assertEqual(client.get(reverse("ai_inspection:admin_stats")).status_code, 200)
