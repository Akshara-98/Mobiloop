"""Run ONNX damage model self-test on 5 sample images from datasets/processed/test."""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.ai_inspection.services import predict_image


class Command(BaseCommand):
    help = "Run the ONNX damage model on 5 sample test images and print predictions."

    def handle(self, *args, **options):
        test_root = Path(settings.BASE_DIR) / "datasets" / "processed" / "test"
        if not test_root.exists():
            self.stdout.write(self.style.WARNING(f"Test folder not found at {test_root}"))
            return

        images = sorted(
            [p for p in test_root.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
        )[:5]
        if not images:
            self.stdout.write(self.style.WARNING("No images found in datasets/processed/test."))
            return

        for img_path in images:
            res = predict_image(img_path)
            true_cls = img_path.parent.name
            self.stdout.write(
                f"[{true_cls}] {img_path.name} -> {res['predicted_label']} "
                f"({res['confidence']:.2%}, uncertain={res['is_uncertain']}) probs={res['probabilities']}"
            )
