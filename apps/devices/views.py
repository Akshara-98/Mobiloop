"""Views for device catalog, matching, donation, detail, QR, inspection, and feedback."""
import logging

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Case, IntegerField, Value, When
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from apps.accounts.permissions import donor_required, technician_required
from apps.ai_inspection.models import AIDamageReport

from .filters import DeviceFilter
from .forms import DeviceDonationForm, DevicePhotoUploadForm, FeedbackForm, InspectionForm
from .models import Device, DevicePhoto, Feedback
from .services import (
    InvalidTransitionError,
    build_qr_png,
    create_donation,
    generate_device_qr,
    record_inspection,
    save_device_photos,
)

logger = logging.getLogger(__name__)


def _compute_best_match_ids(queryset, user) -> set[int]:
    """Identify devices matching an authenticated borrower's height and weight profile."""
    if not user.is_authenticated or not getattr(user, "is_borrower", False):
        return set()
    profile = getattr(user, "borrower_profile", None)
    if not profile or (profile.height_cm is None and profile.weight_kg is None):
        return set()

    matches = []
    for d in queryset:
        ok = True
        if profile.height_cm is not None:
            if d.height_min_cm is not None and profile.height_cm < d.height_min_cm:
                ok = False
            if d.height_max_cm is not None and profile.height_cm > d.height_max_cm:
                ok = False
        if profile.weight_kg is not None and d.weight_capacity_kg is not None:
            if profile.weight_kg > d.weight_capacity_kg:
                ok = False
        if ok:
            matches.append(d.pk)
    return set(matches)


def device_list_view(request):
    qs = Device.objects.select_related("category", "donor").exclude(status=Device.Status.RETIRED)
    device_filter = DeviceFilter(request.GET, queryset=qs)
    filtered_qs = device_filter.qs

    best_match_ids = _compute_best_match_ids(filtered_qs, request.user)
    sort = request.GET.get("sort", "best_match")
    if sort == "best_match" and best_match_ids:
        filtered_qs = filtered_qs.annotate(
            is_match=Case(
                When(pk__in=best_match_ids, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            ),
            is_avail=Case(
                When(status=Device.Status.AVAILABLE, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            ),
        ).order_by("is_match", "is_avail", "-created_at")
    elif sort == "newest":
        filtered_qs = filtered_qs.order_by("-created_at")
    else:
        filtered_qs = filtered_qs.annotate(
            is_avail=Case(
                When(status=Device.Status.AVAILABLE, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            )
        ).order_by("is_avail", "-created_at")

    return render(
        request,
        "devices/list.html",
        {
            "filter": device_filter,
            "devices": filtered_qs,
            "best_match_ids": best_match_ids,
            "sort": sort,
        },
    )


def device_detail_view(request, pk: int):
    device = get_object_or_404(
        Device.objects.select_related("category", "donor").prefetch_related("photos__ai_report", "inspections__technician", "feedbacks__user"),
        pk=pk,
    )
    can_see_ai = request.user.is_authenticated and (
        request.user.role in ("TECHNICIAN", "ADMIN") or request.user.is_superuser
    )
    lifecycle_steps = [
        (Device.Status.DONATED, "Donated"),
        (Device.Status.INSPECTION_PENDING, "Inspected"),
        (Device.Status.AVAILABLE, "Available"),
        (Device.Status.LENT, "Lent"),
        (Device.Status.RETURNED, "Returned"),
        (Device.Status.REINSPECTION, "Re-inspected"),
    ]
    photo_form = DevicePhotoUploadForm() if can_see_ai or (request.user.is_authenticated and request.user == device.donor) else None
    feedback_form = None
    if request.user.is_authenticated and request.user.role == "BORROWER":
        has_returned_loan = device.loans.filter(borrower=request.user, status__in=["RETURNED", "TRANSFERRED"]).exists()
        already_reviewed = Feedback.objects.filter(user=request.user, device=device).exists()
        if has_returned_loan and not already_reviewed:
            feedback_form = FeedbackForm()

    return render(
        request,
        "devices/detail.html",
        {
            "device": device,
            "can_see_ai": can_see_ai,
            "lifecycle_steps": lifecycle_steps,
            "max_transfers": settings.DEVICE_MAX_TRANSFERS_BEFORE_REINSPECTION,
            "photo_form": photo_form,
            "feedback_form": feedback_form,
            "borrower_approved": (
                request.user.is_authenticated
                and hasattr(request.user, "borrower_profile")
                and request.user.borrower_profile.is_approved
            ),
        },
    )


def device_qr_view(request, pk: int):
    """QR label for a device, pointing at the address the site is being visited on."""
    get_object_or_404(Device, pk=pk)
    url = request.build_absolute_uri(reverse("devices:detail", kwargs={"pk": pk}))
    return HttpResponse(build_qr_png(url), content_type="image/png")


@donor_required
def donate_device_view(request):
    if request.method == "POST":
        form = DeviceDonationForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                device = create_donation(form, donor=request.user, photo_files=form.cleaned_data.get("photos") or [])
            except ValidationError as exc:
                messages.error(request, "; ".join(exc.messages))
            else:
                messages.success(
                    request,
                    f"Thank you for donating '{device.name}'! Our technicians have been notified.",
                )
                if device.failed_uploads:
                    messages.warning(
                        request,
                        f"Your donation was saved, but we couldn't store the {' and '.join(device.failed_uploads)}.",
                    )
                return redirect("devices:detail", pk=device.pk)
    else:
        form = DeviceDonationForm(initial={"city": request.user.city})

    return render(request, "devices/donate.html", {"form": form})


@donor_required
def my_donations_view(request):
    devices = Device.objects.filter(donor=request.user).select_related("category")
    return render(request, "devices/my_donations.html", {"devices": devices})


@login_required
def upload_device_photos_view(request, pk: int):
    device = get_object_or_404(Device, pk=pk)
    if request.method != "POST":
        return redirect("devices:detail", pk=pk)

    is_privileged = request.user.role in ("TECHNICIAN", "ADMIN") or request.user.is_superuser
    is_donor = request.user == device.donor
    if not (is_privileged or is_donor):
        messages.error(request, "You do not have permission to upload photos for this device.")
        return redirect("devices:detail", pk=pk)

    stage = request.POST.get("stage", DevicePhoto.Stage.INSPECTION if is_privileged else DevicePhoto.Stage.DONATION)
    if stage not in dict(DevicePhoto.Stage.choices):
        stage = DevicePhoto.Stage.INSPECTION

    form = DevicePhotoUploadForm(request.POST, request.FILES)
    if form.is_valid():
        try:
            save_device_photos(device, form.cleaned_data["photos"], uploaded_by=request.user, stage=stage)
            messages.success(request, "Photos uploaded (EXIF metadata stripped) and queued for AI check.")
        except ValidationError as exc:
            messages.error(request, "; ".join(exc.messages))
        except Exception:
            logger.exception("Could not store photos for device %s", device.pk)
            messages.error(request, "We couldn't store your photos. Please try again later.")
    else:
        messages.error(request, "Please select 1–5 valid image files.")
    return redirect("devices:detail", pk=pk)


@technician_required
def inspection_queue_view(request):
    queue = (
        Device.objects.filter(
            status__in=[
                Device.Status.DONATED,
                Device.Status.INSPECTION_PENDING,
                Device.Status.REFURBISHING,
                Device.Status.RETURNED,
                Device.Status.REINSPECTION,
            ]
        )
        .select_related("category", "donor")
        .order_by("-needs_attention", "updated_at")
    )
    return render(request, "devices/inspection_queue.html", {"devices": queue})


@technician_required
def inspect_device_view(request, pk: int):
    device = get_object_or_404(
        Device.objects.select_related("category", "donor").prefetch_related("photos__ai_report"),
        pk=pk,
    )
    photos = device.photos.select_related("ai_report").all()
    latest_ai_report = (
        AIDamageReport.objects.filter(device_photo__device=device)
        .order_by("-created_at")
        .first()
    )

    if request.method == "POST":
        form = InspectionForm(request.POST)
        if form.is_valid():
            checklist = {
                "cleaned": form.cleaned_data["cleaned"],
                "brakes_checked": form.cleaned_data["brakes_checked"],
                "wheels_ok": form.cleaned_data["wheels_ok"],
                "frame_ok": form.cleaned_data["frame_ok"],
                "repaired": form.cleaned_data["repaired"],
            }
            try:
                record_inspection(
                    device=device,
                    technician=request.user,
                    checklist=checklist,
                    result=form.cleaned_data["result"],
                    notes=form.cleaned_data["notes"],
                    ai_report=latest_ai_report,
                )
            except InvalidTransitionError as exc:
                messages.error(request, str(exc))
            else:
                if form.cleaned_data["result"] == "PASS":
                    messages.success(request, f"Inspection PASSED. '{device.name}' is now AVAILABLE.")
                else:
                    messages.warning(request, f"Inspection FAILED. '{device.name}' moved to REFURBISHING.")
                return redirect("devices:inspection_queue")
    else:
        form = InspectionForm()

    return render(
        request,
        "devices/inspect.html",
        {
            "device": device,
            "form": form,
            "photos": photos,
            "photo_form": DevicePhotoUploadForm(),
            "ai_min_confidence": settings.AI_MIN_CONFIDENCE,
        },
    )


@login_required
def submit_feedback_view(request, pk: int):
    device = get_object_or_404(Device, pk=pk)
    if request.method != "POST":
        return redirect("devices:detail", pk=pk)
    if Feedback.objects.filter(user=request.user, device=device).exists():
        messages.info(request, "You have already submitted feedback for this device.")
        return redirect("devices:detail", pk=pk)
    if not device.loans.filter(borrower=request.user, status__in=["RETURNED", "TRANSFERRED"]).exists():
        messages.error(request, "You can leave feedback only after returning a borrowed device.")
        return redirect("devices:detail", pk=pk)

    form = FeedbackForm(request.POST)
    if form.is_valid():
        fb = form.save(commit=False)
        fb.user = request.user
        fb.device = device
        fb.save()
        messages.success(request, "Thank you for sharing your feedback!")
    return redirect("devices:detail", pk=pk)
