"""Export technician-reviewed AI damage reports as CSV for retraining."""
import csv
from pathlib import Path

from django.core.management.base import BaseCommand

from apps.ai_inspection.models import AIDamageReport


class Command(BaseCommand):
    help = "Export technician-reviewed AI damage reports to a CSV file for future retraining."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            default="ai_feedback_export.csv",
            help="Destination CSV path.",
        )

    def handle(self, *args, **options):
        out_path = Path(options["output"])
        qs = AIDamageReport.objects.exclude(
            technician_decision=AIDamageReport.TechnicianDecision.NONE
        ).select_related("device_photo__device", "reviewed_by")

        with open(out_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "report_id",
                "device_id",
                "device_name",
                "stage",
                "image_path",
                "model_version",
                "predicted_label",
                "confidence",
                "technician_decision",
                "technician_notes",
                "reviewed_by",
                "reviewed_at",
            ])
            for r in qs:
                writer.writerow([
                    r.pk,
                    r.device_photo.device_id,
                    r.device_photo.device.name,
                    r.device_photo.stage,
                    r.device_photo.image.name,
                    r.model_version,
                    r.predicted_label,
                    r.confidence,
                    r.technician_decision,
                    r.technician_notes,
                    r.reviewed_by.email if r.reviewed_by else "",
                    r.reviewed_at.isoformat() if r.reviewed_at else "",
                ])

        self.stdout.write(self.style.SUCCESS(f"Exported {qs.count()} reviewed AI reports to {out_path}"))
