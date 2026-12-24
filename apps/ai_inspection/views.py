"""Views for technician AI review, needs-attention queue, and admin AI statistics."""
from django.contrib import messages
from django.db.models import Count, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.permissions import admin_required, technician_required
from apps.devices.models import Device

from .management.commands.export_ai_feedback import write_feedback_csv
from .models import AIDamageReport
from .services import analyze_device_photo


@technician_required
def review_ai_report_view(request, pk: int):
    report = get_object_or_404(AIDamageReport.objects.select_related("device_photo__device"), pk=pk)
    if request.method == "POST":
        decision = request.POST.get("technician_decision", "").upper()
        notes = request.POST.get("technician_notes", "").strip()
        if decision not in (AIDamageReport.TechnicianDecision.CONFIRMED, AIDamageReport.TechnicianDecision.OVERRIDDEN):
            messages.error(request, "Please select Confirmed or Overridden.")
        else:
            report.technician_decision = decision
            report.technician_notes = notes
            report.reviewed_by = request.user
            report.reviewed_at = timezone.now()
            report.save(update_fields=["technician_decision", "technician_notes", "reviewed_by", "reviewed_at"])
            messages.success(request, f"AI suggestion marked as {report.get_technician_decision_display()}.")
    return redirect("devices:inspect", pk=report.device_photo.device_id)


@technician_required
def needs_attention_view(request):
    devices = (
        Device.objects.filter(needs_attention=True)
        .select_related("category", "donor")
        .order_by("-updated_at")
    )
    return render(request, "ai_inspection/needs_attention.html", {"devices": devices})


def get_ai_stats_dict() -> dict:
    total = AIDamageReport.objects.filter(status=AIDamageReport.Status.DONE).count()
    failed = AIDamageReport.objects.filter(status=AIDamageReport.Status.FAILED).count()
    damaged = AIDamageReport.objects.filter(status=AIDamageReport.Status.DONE, predicted_label="DAMAGED").count()
    good = AIDamageReport.objects.filter(status=AIDamageReport.Status.DONE, predicted_label="GOOD").count()
    uncertain = AIDamageReport.objects.filter(status=AIDamageReport.Status.DONE, is_uncertain=True).count()
    confirmed = AIDamageReport.objects.filter(technician_decision=AIDamageReport.TechnicianDecision.CONFIRMED).count()
    overridden = AIDamageReport.objects.filter(technician_decision=AIDamageReport.TechnicianDecision.OVERRIDDEN).count()
    reviewed = confirmed + overridden
    agreement_rate = round((confirmed / reviewed) * 100, 1) if reviewed else 0.0
    damaged_ratio = round((damaged / total) * 100, 1) if total else 0.0

    return {
        "total_predictions": total,
        "failed_predictions": failed,
        "damaged_count": damaged,
        "good_count": good,
        "uncertain_count": uncertain,
        "confirmed_count": confirmed,
        "overridden_count": overridden,
        "agreement_rate": agreement_rate,
        "damaged_ratio": damaged_ratio,
    }


@admin_required
def admin_ai_stats_view(request):
    stats = get_ai_stats_dict()
    recent_reports = (
        AIDamageReport.objects.select_related("device_photo__device", "reviewed_by")
        .order_by("-created_at")[:25]
    )
    return render(
        request,
        "ai_inspection/admin_stats.html",
        {"stats": stats, "recent_reports": recent_reports},
    )


@admin_required
@require_POST
def retry_failed_reports_view(request):
    """Run the AI check again for photos whose earlier check failed."""
    failed = AIDamageReport.objects.filter(status=AIDamageReport.Status.FAILED)
    reports = [analyze_device_photo(photo_id) for photo_id in failed.values_list("device_photo_id", flat=True)[:20]]
    done = sum(report.status == AIDamageReport.Status.DONE for report in reports)
    messages.info(request, f"Re-checked {len(reports)} photo(s): {done} got a prediction.")
    return redirect("ai_inspection:admin_stats")


@admin_required
def export_ai_feedback_view(request):
    """Download the technician-reviewed AI reports as a CSV file."""
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="ai_feedback_export.csv"'
    write_feedback_csv(response)
    return response


@admin_required
def admin_ai_stats_json_view(request):
    return JsonResponse(get_ai_stats_dict())
