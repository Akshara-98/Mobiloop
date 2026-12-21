"""ONNX Runtime inference service for assistive-device damage suggestions (advisory only)."""
import json
import logging
import os
from pathlib import Path

import numpy as np
from django.conf import settings
from PIL import Image

from apps.devices.models import DevicePhoto

from .models import AIDamageReport

logger = logging.getLogger(__name__)

# ImageNet normalization constants (must match ml/train.py exactly)
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

# Lazy process-level singletons
_SESSION = None
_LABELS_META = None
_LOADED_PATH = None


def load_labels_meta(labels_path: str | None = None) -> dict:
    path = Path(labels_path or settings.AI_LABELS_PATH)
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "model_version": "untrained",
        "classes": ["GOOD", "DAMAGED"],
        "damaged_class": "DAMAGED",
        "decision_threshold": 0.5,
        "input_size": 224,
    }


def get_onnx_session(model_path: str | None = None):
    """Lazily load and cache the ONNX Runtime session once per process."""
    global _SESSION, _LABELS_META, _LOADED_PATH
    resolved = str(model_path or settings.AI_MODEL_PATH)
    if _SESSION is not None and _LOADED_PATH == resolved:
        return _SESSION, _LABELS_META

    if not os.path.exists(resolved):
        raise FileNotFoundError(f"ONNX model file not found at: {resolved}")

    import onnxruntime as ort

    providers = ["CPUExecutionProvider"]
    _SESSION = ort.InferenceSession(resolved, providers=providers)
    _LABELS_META = load_labels_meta()
    _LOADED_PATH = resolved
    return _SESSION, _LABELS_META


def reset_model_cache() -> None:
    """Clear singleton cache (used in tests or after model replacement)."""
    global _SESSION, _LABELS_META, _LOADED_PATH
    _SESSION = None
    _LABELS_META = None
    _LOADED_PATH = None


def preprocess_image(image_source, input_size: int = 224) -> np.ndarray:
    """
    Resize & center-crop image to input_size x input_size, scale to [0, 1],
    normalize with ImageNet mean/std, and return NCHW float32 array of shape (1, 3, H, W).
    Must match ml/dataset_utils.py eval transform exactly.
    """
    if isinstance(image_source, Image.Image):
        img = image_source.convert("RGB")
    else:
        img = Image.open(image_source).convert("RGB")

    # Resize shorter side to int(input_size * 256 / 224), then center-crop to input_size
    resize_target = int(round(input_size * 256 / 224))
    w, h = img.size
    if w <= h:
        new_w = resize_target
        new_h = int(round(h * resize_target / max(w, 1)))
    else:
        new_h = resize_target
        new_w = int(round(w * resize_target / max(h, 1)))
    img = img.resize((new_w, new_h), Image.BILINEAR)

    left = (new_w - input_size) // 2
    top = (new_h - input_size) // 2
    img = img.crop((left, top, left + input_size, top + input_size))

    arr = np.asarray(img, dtype=np.float32) / 255.0
    arr = (arr - IMAGENET_MEAN) / IMAGENET_STD
    arr = np.transpose(arr, (2, 0, 1))  # HWC -> CHW
    return np.expand_dims(arr, axis=0)  # CHW -> NCHW


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits)
    exp = np.exp(shifted)
    return exp / np.sum(exp)


def predict_image(image_source) -> dict:
    """
    Run ONNX damage inference on a single image path, file-like object, or PIL Image.
    Returns label, confidence, probabilities, is_uncertain, and model_version.
    """
    session, meta = get_onnx_session()
    classes = meta.get("classes", ["GOOD", "DAMAGED"])
    input_size = int(meta.get("input_size", 224))
    damaged_class = meta.get("damaged_class", "DAMAGED")
    threshold = float(meta.get("decision_threshold", 0.5))
    model_version = meta.get("model_version", "mobilenetv2-v1")

    tensor = preprocess_image(image_source, input_size=input_size)
    input_name = session.get_inputs()[0].name
    outputs = session.run(None, {input_name: tensor})
    logits = np.squeeze(outputs[0])
    if logits.ndim == 0:
        probs = np.array([1.0 - float(logits), float(logits)], dtype=np.float32)
    else:
        probs = _softmax(logits)

    prob_map = {cls: round(float(probs[i]), 4) for i, cls in enumerate(classes)}

    # For binary case, honor recall-prioritized decision threshold for DAMAGED
    if len(classes) == 2 and damaged_class in prob_map:
        damaged_prob = prob_map[damaged_class]
        other_class = [c for c in classes if c != damaged_class][0]
        if damaged_prob >= threshold:
            predicted_label = damaged_class
            confidence = damaged_prob
        else:
            predicted_label = other_class
            confidence = prob_map[other_class]
    else:
        idx = int(np.argmax(probs))
        predicted_label = classes[idx]
        confidence = float(probs[idx])

    is_uncertain = confidence < float(settings.AI_MIN_CONFIDENCE)
    return {
        "model_version": model_version,
        "predicted_label": predicted_label,
        "confidence": round(float(confidence), 4),
        "probabilities": prob_map,
        "is_uncertain": is_uncertain,
    }


def analyze_device_photo(device_photo_id: int) -> AIDamageReport:
    """
    Create/update AIDamageReport for a DevicePhoto.
    NEVER changes device.status automatically!
    On high-confidence DAMAGED predictions for RETURN/HANDOVER photos, flags needs_attention
    and notifies technicians + admins.
    """
    photo = DevicePhoto.objects.select_related("device").get(pk=device_photo_id)
    report, _ = AIDamageReport.objects.get_or_create(device_photo=photo)

    try:
        photo.image.open("rb")
        with photo.image as fh:
            result = predict_image(fh)
        report.model_version = result["model_version"]
        report.predicted_label = result["predicted_label"]
        report.confidence = result["confidence"]
        report.probabilities = result["probabilities"]
        report.is_uncertain = result["is_uncertain"]
        report.status = AIDamageReport.Status.DONE
        report.error_message = ""
        report.save()
    except Exception as exc:
        logger.warning("AI inspection failed for photo %s: %s", device_photo_id, exc)
        report.status = AIDamageReport.Status.FAILED
        report.error_message = str(exc)[:250]
        report.is_uncertain = True
        report.save()
        return report

    # High-confidence DAMAGED alert on RETURN / HANDOVER photos (advisory only — status unchanged!)
    if (
        report.predicted_label == "DAMAGED"
        and report.confidence >= float(settings.AI_HIGH_CONFIDENCE_ALERT)
        and photo.stage in (DevicePhoto.Stage.RETURN, DevicePhoto.Stage.HANDOVER)
    ):
        device = photo.device
        device.needs_attention = True
        device.needs_attention_reason = (
            f"AI flagged possible damage ({int(report.confidence * 100)}% confidence) on {photo.get_stage_display()} photo."
        )
        device.save(update_fields=["needs_attention", "needs_attention_reason", "updated_at"])

        from apps.notifications.services import notify_roles

        notify_roles(
            ["TECHNICIAN", "ADMIN"],
            message=(
                f"AI damage alert (suggestion only): '{device.name}' {photo.get_stage_display().lower()} "
                f"photo flagged DAMAGED ({int(report.confidence * 100)}% confidence). Manual inspection required."
            ),
            notification_type="AI_DAMAGE_ALERT",
            email_subject="MobiLoop AI Alert: Device photo needs inspection",
        )

    return report


def schedule_photo_inspection(device_photo_id: int) -> None:
    """Dispatch AI analysis via Celery or synchronous fallback depending on AI_RUN_ASYNC."""
    if getattr(settings, "AI_RUN_ASYNC", False):
        try:
            from .tasks import analyze_device_photo_task

            analyze_device_photo_task.delay(device_photo_id)
            return
        except Exception as exc:
            logger.warning("Async AI task dispatch failed, falling back to sync: %s", exc)
    analyze_device_photo(device_photo_id)
