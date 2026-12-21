"""Seed MobiLoop with categories, demo users per role, 15 devices, sample photos, and AI reports."""
import io

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone
from PIL import Image, ImageDraw

from apps.accounts.models import BorrowerProfile, TechnicianProfile, User
from apps.ai_inspection.models import AIDamageReport
from apps.devices.models import Device, DeviceCategory, DevicePhoto
from apps.devices.services import generate_device_qr
from apps.loans.models import Loan
from apps.notifications.models import Notification


def _make_sample_png(label: str, bg_color: tuple[int, int, int]) -> ContentFile:
    img = Image.new("RGB", (480, 320), color=bg_color)
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, 460, 300], outline=(255, 255, 255), width=4)
    draw.text((40, 145), label[:32], fill=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return ContentFile(buf.getvalue(), name=f"{label.lower().replace(' ', '_')[:20]}.png")


class Command(BaseCommand):
    help = "Seed demo categories, users, 15 assistive devices, sample photos, and AI reports."

    def handle(self, *args, **options):
        cats_data = [
            ("Wheelchairs", "wheelchairs", 60, 2, "bi-person-wheelchair"),
            ("Walkers", "walkers", 45, 2, "bi-universal-access"),
            ("Crutches", "crutches", 30, 2, "bi-crutches" if False else "bi-plus-circle"),
            ("Walking Sticks", "walking-sticks", 30, 2, "bi-slash-lg"),
            ("Hearing Aids", "hearing-aids", 90, 1, "bi-ear"),
        ]
        cats = {}
        for name, slug, days, max_ext, icon in cats_data:
            obj, _ = DeviceCategory.objects.get_or_create(
                slug=slug,
                defaults={"name": name, "default_loan_days": days, "max_extensions": max_ext, "icon": icon},
            )
            cats[slug] = obj

        # Demo users (passwordless email OTP — superuser can also be created separately)
        admin, _ = User.objects.get_or_create(
            email="admin@mobiloop.demo",
            defaults={"full_name": "Maya Patel (Admin)", "role": User.Role.ADMIN, "city": "Austin", "phone": "+15550000001", "is_active": True, "is_verified": True, "is_staff": True},
        )
        tech, _ = User.objects.get_or_create(
            email="tech@mobiloop.demo",
            defaults={"full_name": "David Chen (Tech)", "role": User.Role.TECHNICIAN, "city": "Austin", "phone": "+15550000002", "is_active": True, "is_verified": True},
        )
        TechnicianProfile.objects.get_or_create(user=tech, defaults={"skills": "Wheelchairs, Brakes, Walkers"})

        donor, _ = User.objects.get_or_create(
            email="donor@mobiloop.demo",
            defaults={"full_name": "Elena Rostova (Donor)", "role": User.Role.DONOR, "city": "Austin", "phone": "+15550000003", "is_active": True, "is_verified": True},
        )
        borrower1, _ = User.objects.get_or_create(
            email="borrower1@mobiloop.demo",
            defaults={"full_name": "Samuel Okafor", "role": User.Role.BORROWER, "city": "Austin", "phone": "+15550000004", "is_active": True, "is_verified": True},
        )
        BorrowerProfile.objects.get_or_create(
            user=borrower1,
            defaults={"height_cm": 175, "weight_kg": 76.0, "approval_status": BorrowerProfile.ApprovalStatus.APPROVED, "approved_by": admin, "approved_at": timezone.now()},
        )
        borrower2, _ = User.objects.get_or_create(
            email="borrower2@mobiloop.demo",
            defaults={"full_name": "Priya Nair", "role": User.Role.BORROWER, "city": "Dallas", "phone": "+15550000005", "is_active": True, "is_verified": True},
        )
        BorrowerProfile.objects.get_or_create(
            user=borrower2,
            defaults={"height_cm": 162, "weight_kg": 58.0, "approval_status": BorrowerProfile.ApprovalStatus.PENDING},
        )

        # 15 devices across statuses
        device_specs = [
            ("Lightweight Folding Wheelchair", "wheelchairs", "AVAILABLE", "GOOD", "MEDIUM", 120, 155, 190, "Austin", (0, 52, 113)),
            ("Heavy-Duty Transport Wheelchair", "wheelchairs", "AVAILABLE", "EXCELLENT", "LARGE", 160, 165, 200, "Dallas", (29, 75, 143)),
            ("Pediatric Manual Wheelchair", "wheelchairs", "LENT", "GOOD", "SMALL", 70, 110, 150, "Austin", (27, 107, 68)),
            ("Reclining Recovery Wheelchair", "wheelchairs", "INSPECTION_PENDING", "FAIR", "LARGE", 130, 160, 195, "Austin", (137, 81, 0)),
            ("Four-Wheel Rollator Walker", "walkers", "AVAILABLE", "EXCELLENT", "ADJUSTABLE", 135, 150, 195, "Austin", (0, 52, 113)),
            ("Folding Aluminum Walker", "walkers", "AVAILABLE", "GOOD", "MEDIUM", 115, 155, 185, "Houston", (27, 107, 68)),
            ("Padded Bariatric Walker", "walkers", "REFURBISHING", "NEEDS_REPAIR", "LARGE", 180, 160, 200, "Dallas", (186, 26, 26)),
            ("Ergonomic Forearm Crutches", "crutches", "AVAILABLE", "GOOD", "ADJUSTABLE", 125, 145, 190, "Austin", (29, 75, 143)),
            ("Tall Underarm Crutches Pair", "crutches", "LENT", "GOOD", "LARGE", 110, 175, 200, "Austin", (0, 52, 113)),
            ("Youth Aluminum Crutches", "crutches", "REINSPECTION", "FAIR", "SMALL", 75, 120, 155, "Dallas", (137, 81, 0)),
            ("Adjustable Quad Walking Cane", "walking-sticks", "AVAILABLE", "EXCELLENT", "ADJUSTABLE", 110, 145, 190, "Austin", (27, 107, 68)),
            ("Carbon Fiber Trekking Cane", "walking-sticks", "AVAILABLE", "GOOD", "ADJUSTABLE", 100, 150, 195, "Houston", (0, 52, 113)),
            ("Wooden Classic Walking Stick", "walking-sticks", "RETURNED", "FAIR", "MEDIUM", 95, 160, 185, "Austin", (137, 81, 0)),
            ("Behind-the-Ear Hearing Aid Kit", "hearing-aids", "AVAILABLE", "EXCELLENT", "ADJUSTABLE", None, None, None, "Austin", (29, 75, 143)),
            ("Rechargeable Digital Hearing Aid", "hearing-aids", "INSPECTION_PENDING", "GOOD", "ADJUSTABLE", None, None, None, "Dallas", (0, 52, 113)),
        ]

        created_devices = []
        for idx, (name, cat_slug, status, cond, size, cap, hmin, hmax, city, color) in enumerate(device_specs):
            dev, created = Device.objects.get_or_create(
                name=name,
                defaults={
                    "category": cats[cat_slug],
                    "donor": donor,
                    "description": f"Refurbished community {cats[cat_slug].name.lower()} donated in {city}.",
                    "condition": cond,
                    "size": size,
                    "weight_capacity_kg": cap,
                    "height_min_cm": hmin,
                    "height_max_cm": hmax,
                    "city": city,
                    "status": status,
                    "times_transferred": 1 if idx == 2 else 0,
                    "needs_attention": idx in (6, 9),
                    "needs_attention_reason": "Sample AI alert: possible surface rust detected" if idx in (6, 9) else "",
                },
            )
            if created:
                img_file = _make_sample_png(name, color)
                dev.photo.save(img_file.name, img_file, save=True)
                generate_device_qr(dev)
                photo = DevicePhoto.objects.create(
                    device=dev,
                    image=_make_sample_png(f"{name} photo", color),
                    uploaded_by=donor,
                    stage=DevicePhoto.Stage.DONATION if idx < 10 else DevicePhoto.Stage.RETURN,
                )
                AIDamageReport.objects.create(
                    device_photo=photo,
                    model_version="mobilenetv2-rust-v1",
                    predicted_label="DAMAGED" if idx in (6, 9) else "GOOD",
                    confidence=0.89 if idx in (6, 9) else 0.92,
                    is_uncertain=False,
                    probabilities={"GOOD": 0.11, "DAMAGED": 0.89} if idx in (6, 9) else {"GOOD": 0.92, "DAMAGED": 0.08},
                    status=AIDamageReport.Status.DONE,
                    technician_decision=AIDamageReport.TechnicianDecision.CONFIRMED if idx in (0, 6) else AIDamageReport.TechnicianDecision.NONE,
                    reviewed_by=tech if idx in (0, 6) else None,
                    reviewed_at=timezone.now() if idx in (0, 6) else None,
                )
            created_devices.append(dev)

        # Sample active loan
        lent_dev = Device.objects.filter(status=Device.Status.LENT).first()
        if lent_dev and not Loan.objects.filter(device=lent_dev, status__in=Loan.ACTIVE_STATUSES).exists():
            today = timezone.localdate()
            Loan.objects.create(
                device=lent_dev,
                borrower=borrower1,
                start_date=today - timezone.timedelta(days=10),
                due_date=today + timezone.timedelta(days=20),
                status=Loan.Status.ACTIVE,
            )

        Notification.objects.get_or_create(
            user=tech,
            type="AI_DAMAGE_ALERT",
            defaults={"message": "Sample alert: Padded Bariatric Walker photo flagged DAMAGED (89% confidence)."},
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded {len(cats)} categories, 5 demo users, and {len(created_devices)} devices.\n"
                "Demo emails (use passwordless Email OTP, printed to console in dev):\n"
                "  admin@mobiloop.demo | tech@mobiloop.demo | donor@mobiloop.demo | borrower1@mobiloop.demo | borrower2@mobiloop.demo"
            )
        )
