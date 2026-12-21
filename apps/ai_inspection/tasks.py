from celery import shared_task

from .services import analyze_device_photo


@shared_task
def analyze_device_photo_task(device_photo_id: int):
    report = analyze_device_photo(device_photo_id)
    return {"report_id": report.pk, "status": report.status, "label": report.predicted_label}
