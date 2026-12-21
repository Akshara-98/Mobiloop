"""Views for early return (CENTER) and direct borrower-to-borrower handover (DIRECT) with QR/code."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.models import BorrowerProfile, User
from apps.devices.forms import DevicePhotoUploadForm
from apps.loans.models import Loan

from .models import TransferRequest
from .services import (
    TransferError,
    build_transfer_qr_png_bytes,
    confirm_direct_handover,
    initiate_transfer,
)


@login_required
def transfer_list_view(request):
    transfers = (
        TransferRequest.objects.filter(Q(from_user=request.user) | Q(to_user=request.user))
        .select_related("loan__device__category", "from_user", "to_user")
    )
    active_loans = Loan.objects.filter(borrower=request.user, status__in=Loan.ACTIVE_STATUSES).select_related("device")
    return render(
        request,
        "transfers/list.html",
        {"transfers": transfers, "active_loans": active_loans},
    )


@login_required
def initiate_transfer_view(request, loan_id: int):
    loan = get_object_or_404(Loan.objects.select_related("device__category", "borrower"), pk=loan_id)
    if loan.borrower_id != request.user.id and not request.user.is_admin_role:
        raise PermissionDenied()

    approved_borrowers = User.objects.filter(
        role=User.Role.BORROWER,
        is_active=True,
        borrower_profile__approval_status=BorrowerProfile.ApprovalStatus.APPROVED,
    ).exclude(pk=request.user.pk)

    if request.method == "POST":
        method = request.POST.get("method", TransferRequest.Method.DIRECT)
        to_user_id = request.POST.get("to_user_id")
        to_user = User.objects.filter(pk=to_user_id).first() if to_user_id else None
        checklist = {
            "clean": bool(request.POST.get("clean")),
            "brakes_ok": bool(request.POST.get("brakes_ok")),
            "wheels_ok": bool(request.POST.get("wheels_ok")),
            "frame_ok": bool(request.POST.get("frame_ok")),
        }
        notes = request.POST.get("condition_notes", "")
        files = request.FILES.getlist("photos") if request.FILES else []

        try:
            transfer, plain_code = initiate_transfer(
                loan=loan,
                from_user=request.user,
                method=method,
                to_user=to_user,
                from_checklist=checklist,
                condition_notes=notes,
                photo_files=files or None,
            )
        except TransferError as exc:
            messages.error(request, str(exc))
        else:
            if plain_code:
                # Show plain code ONCE in session flash context — never stored in DB or logs
                request.session[f"transfer_code_{transfer.pk}"] = plain_code
                messages.success(
                    request,
                    "Direct handover created! Share the 6-digit code or QR with the next borrower within 48 hours.",
                )
                return redirect("transfers:detail", pk=transfer.pk)
            messages.success(request, "Device marked for center return and queued for re-inspection.")
            return redirect("transfers:list")

    return render(
        request,
        "transfers/initiate.html",
        {
            "loan": loan,
            "approved_borrowers": approved_borrowers,
            "photo_form": DevicePhotoUploadForm(),
        },
    )


@login_required
def transfer_detail_view(request, pk: int):
    transfer = get_object_or_404(
        TransferRequest.objects.select_related("loan__device__category", "from_user", "to_user"),
        pk=pk,
    )
    if request.user not in (transfer.from_user, transfer.to_user) and not request.user.is_admin_role:
        raise PermissionDenied()

    # Pop once-only code only for sender
    plain_code = None
    if request.user == transfer.from_user:
        plain_code = request.session.get(f"transfer_code_{transfer.pk}")

    return render(
        request,
        "transfers/detail.html",
        {"transfer": transfer, "plain_code": plain_code},
    )


@login_required
def transfer_qr_view(request, pk: int):
    transfer = get_object_or_404(TransferRequest, pk=pk)
    if request.user not in (transfer.from_user, transfer.to_user) and not request.user.is_admin_role:
        raise PermissionDenied()
    png = build_transfer_qr_png_bytes(transfer)
    return HttpResponse(png, content_type="image/png")


@login_required
def confirm_transfer_view(request, pk: int):
    transfer = get_object_or_404(
        TransferRequest.objects.select_related("loan__device__category", "from_user", "to_user"),
        pk=pk,
    )
    if request.user != transfer.to_user and not request.user.is_admin_role:
        raise PermissionDenied("Only the receiving borrower can confirm this handover.")

    if request.method == "POST":
        code = request.POST.get("code", "")
        checklist = {
            "clean": bool(request.POST.get("clean")),
            "brakes_ok": bool(request.POST.get("brakes_ok")),
            "wheels_ok": bool(request.POST.get("wheels_ok")),
            "frame_ok": bool(request.POST.get("frame_ok")),
        }
        notes = request.POST.get("condition_notes", "")
        files = request.FILES.getlist("photos") if request.FILES else []
        try:
            new_loan = confirm_direct_handover(
                transfer=transfer,
                to_user=request.user,
                code=code,
                to_checklist=checklist,
                condition_notes=notes,
                photo_files=files or None,
            )
        except TransferError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(
                request,
                f"Handover confirmed! '{new_loan.device.name}' is now assigned to you until {new_loan.due_date.isoformat()}.",
            )
            return redirect("loans:my_loans")

    return render(
        request,
        "transfers/confirm.html",
        {"transfer": transfer, "photo_form": DevicePhotoUploadForm()},
    )
