"""Landing, role-based dashboards, admin approvals queue, and dashboard stats JSON."""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, F
from django.db.models.functions import TruncMonth
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.models import BorrowerProfile, User
from apps.accounts.permissions import admin_required
from apps.ai_inspection.views import get_ai_stats_dict
from apps.devices.models import Device, DeviceCategory
from apps.loans.models import ExtensionRequest, Loan, LoanRequest, WaitingList
from apps.loans.services import LoanError, approve_loan_request, review_extension_request
from apps.notifications.services import notify_user
from apps.transfers.models import TransferRequest


def landing_view(request):
    from django.db.models import Q

    categories = DeviceCategory.objects.annotate(
        available_count=Count("devices", filter=Q(devices__status=Device.Status.AVAILABLE)),
        total_count=Count("devices"),
    )
    stats = {
        "in_circulation": Device.objects.exclude(status=Device.Status.RETIRED).count(),
        "active_loans": Loan.objects.filter(status__in=Loan.ACTIVE_STATUSES).count(),
        "available_now": Device.objects.filter(status=Device.Status.AVAILABLE).count(),
        "transfers_completed": TransferRequest.objects.filter(status=TransferRequest.Status.CONFIRMED).count(),
    }
    return render(
        request,
        "dashboard/landing.html",
        {"categories": categories, "stats": stats},
    )


@login_required
def role_home_view(request):
    role = request.user.role
    if role == User.Role.ADMIN or request.user.is_superuser:
        return redirect("dashboard:admin_dashboard")
    if role == User.Role.TECHNICIAN:
        return redirect("devices:inspection_queue")
    if role == User.Role.DONOR:
        return redirect("devices:my_donations")
    return redirect("loans:my_loans")


def get_admin_stats_payload() -> dict:
    by_status = dict(
        Device.objects.values_list("status").annotate(c=Count("id")).values_list("status", "c")
    )
    in_circulation = Device.objects.exclude(status=Device.Status.RETIRED).count()
    active_loans = Loan.objects.filter(status__in=Loan.ACTIVE_STATUSES).count()
    overdue_loans = Loan.objects.filter(status=Loan.Status.OVERDUE).count()

    # Average waiting time (days) for fulfilled/assigned waiting list entries
    assigned_qs = WaitingList.objects.filter(assigned_at__isnull=False)
    avg_wait_days = 0.0
    if assigned_qs.exists():
        deltas = [(e.assigned_at - e.created_at).total_seconds() / 86400.0 for e in assigned_qs]
        avg_wait_days = round(sum(deltas) / len(deltas), 1)

    top_categories = list(
        LoanRequest.objects.values("category__name")
        .annotate(count=Count("id"))
        .order_by("-count")[:6]
    )
    transfers_by_month = list(
        TransferRequest.objects.filter(status=TransferRequest.Status.CONFIRMED, confirmed_at__isnull=False)
        .annotate(month=TruncMonth("confirmed_at"))
        .values("month")
        .annotate(count=Count("id"))
        .order_by("month")
    )
    return {
        "kpis": {
            "in_circulation": in_circulation,
            "active_loans": active_loans,
            "overdue_loans": overdue_loans,
            "avg_wait_days": avg_wait_days,
            "pending_borrowers": BorrowerProfile.objects.filter(approval_status=BorrowerProfile.ApprovalStatus.PENDING).count(),
            "pending_extensions": ExtensionRequest.objects.filter(status=ExtensionRequest.Status.PENDING).count(),
            "pending_loan_requests": LoanRequest.objects.filter(status=LoanRequest.Status.PENDING).count(),
        },
        "devices_by_status": by_status,
        "top_categories": [
            {"category": row["category__name"], "count": row["count"]} for row in top_categories
        ],
        "transfers_per_month": [
            {"month": row["month"].strftime("%Y-%m"), "count": row["count"]}
            for row in transfers_by_month
            if row["month"]
        ],
        "ai_stats": get_ai_stats_dict(),
    }


@admin_required
def admin_dashboard_view(request):
    payload = get_admin_stats_payload()
    pending_borrowers = BorrowerProfile.objects.filter(
        approval_status=BorrowerProfile.ApprovalStatus.PENDING
    ).select_related("user")[:5]
    return render(
        request,
        "dashboard/admin_dashboard.html",
        {"stats": payload, "pending_borrowers": pending_borrowers},
    )


@admin_required
def admin_stats_json_view(request):
    return JsonResponse(get_admin_stats_payload())


@admin_required
def approvals_queue_view(request):
    pending_borrowers = BorrowerProfile.objects.filter(
        approval_status=BorrowerProfile.ApprovalStatus.PENDING
    ).select_related("user")
    pending_loan_requests = LoanRequest.objects.filter(
        status=LoanRequest.Status.PENDING
    ).select_related("borrower", "category", "preferred_device")
    pending_extensions = ExtensionRequest.objects.filter(
        status=ExtensionRequest.Status.PENDING
    ).select_related("loan__device", "loan__borrower")
    categories = DeviceCategory.objects.all()

    return render(
        request,
        "dashboard/approvals.html",
        {
            "pending_borrowers": pending_borrowers,
            "pending_loan_requests": pending_loan_requests,
            "pending_extensions": pending_extensions,
            "categories": categories,
        },
    )


@admin_required
def review_borrower_view(request, profile_id: int):
    if request.method != "POST":
        return redirect("dashboard:approvals")
    profile = get_object_or_404(BorrowerProfile.objects.select_related("user"), pk=profile_id)
    action = request.POST.get("action")
    notes = request.POST.get("notes", "").strip()
    if action == "approve":
        profile.approval_status = BorrowerProfile.ApprovalStatus.APPROVED
        profile.approved_by = request.user
        profile.approved_at = timezone.now()
        profile.approval_notes = notes
        profile.save()
        notify_user(
            profile.user,
            "Your borrower profile has been approved! You can now request assistive devices.",
            notification_type="BORROWER_APPROVED",
        )
        messages.success(request, f"Approved borrower {profile.user.full_name}.")
    elif action == "reject":
        profile.approval_status = BorrowerProfile.ApprovalStatus.REJECTED
        profile.approved_by = request.user
        profile.approval_notes = notes
        profile.save()
        notify_user(
            profile.user,
            f"Your borrower verification was not approved yet. {notes}".strip(),
            notification_type="BORROWER_REJECTED",
        )
        messages.warning(request, f"Rejected borrower {profile.user.full_name}.")
    return redirect("dashboard:approvals")


@admin_required
def review_loan_request_view(request, req_id: int):
    if request.method != "POST":
        return redirect("dashboard:approvals")
    req = get_object_or_404(LoanRequest.objects.select_related("borrower", "category", "preferred_device"), pk=req_id)
    action = request.POST.get("action")
    if action == "approve":
        try:
            loan = approve_loan_request(req, request.user)
        except LoanError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Loan created for {req.borrower.full_name} ({loan.device.name}).")
    elif action == "reject":
        req.status = LoanRequest.Status.REJECTED
        req.reviewed_by = request.user
        req.save(update_fields=["status", "reviewed_by", "updated_at"])
        notify_user(
            req.borrower,
            f"Your loan request for {req.category.name} could not be approved right now.",
            notification_type="LOAN_REJECTED",
        )
        messages.info(request, "Loan request rejected.")
    return redirect("dashboard:approvals")


@admin_required
def review_extension_view(request, ext_id: int):
    if request.method != "POST":
        return redirect("dashboard:approvals")
    ext = get_object_or_404(ExtensionRequest, pk=ext_id)
    approve = request.POST.get("action") == "approve"
    note = request.POST.get("note", "")
    try:
        review_extension_request(ext, request.user, approve=approve, note=note)
    except LoanError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"Extension request {'approved' if approve else 'declined'}.")
    return redirect("dashboard:approvals")


@admin_required
def update_category_config_view(request, cat_id: int):
    if request.method == "POST":
        cat = get_object_or_404(DeviceCategory, pk=cat_id)
        try:
            cat.default_loan_days = max(1, min(365, int(request.POST.get("default_loan_days", cat.default_loan_days))))
            cat.max_extensions = max(0, min(10, int(request.POST.get("max_extensions", cat.max_extensions))))
            cat.save(update_fields=["default_loan_days", "max_extensions"])
            messages.success(request, f"Updated loan rules for {cat.name}.")
        except ValueError:
            messages.error(request, "Please enter valid integer values.")
    return redirect("dashboard:approvals")
