"""Views for loan requests, borrower loans, extensions, and FIFO waiting list."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.permissions import borrower_required
from apps.devices.forms import DevicePhotoUploadForm
from apps.devices.models import Device, DeviceCategory

from .models import ExtensionRequest, Loan, WaitingList
from .services import (
    LoanError,
    confirm_waiting_assignment,
    join_waiting_list,
    return_loan,
    submit_extension_request,
    submit_loan_request,
)


@borrower_required
def my_loans_view(request):
    loans = (
        Loan.objects.filter(borrower=request.user)
        .select_related("device__category")
        .prefetch_related("extension_requests")
    )
    return render(request, "loans/my_loans.html", {"loans": loans})


@borrower_required
def request_loan_view(request, device_id: int):
    device = get_object_or_404(Device.objects.select_related("category"), pk=device_id)
    if request.method == "POST":
        notes = request.POST.get("notes", "")
        payment_option = request.POST.get("payment_option", "LOAN")
        try:
            submit_loan_request(request.user, device=device, notes=notes, payment_option=payment_option)
        except LoanError as exc:
            messages.error(request, str(exc))
            return redirect("devices:detail", pk=device.pk)
        messages.success(
            request,
            f"Loan request submitted for '{device.name}'.",
        )
        return redirect("loans:my_loans")
    return render(request, "loans/request_loan.html", {"device": device})


@borrower_required
def return_loan_view(request, loan_id: int):
    loan = get_object_or_404(Loan.objects.select_related("device"), pk=loan_id)
    if loan.borrower_id != request.user.id and not request.user.is_admin_role:
        raise PermissionDenied()
    if request.method == "POST":
        photo_form = DevicePhotoUploadForm(request.POST, request.FILES)
        files = request.FILES.getlist("photos") if request.FILES else []
        try:
            return_loan(loan, actor=request.user, photo_files=files or None)
        except LoanError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"'{loan.device.name}' marked returned and queued for re-inspection.")
        return redirect("loans:my_loans")
    return render(request, "loans/return_loan.html", {"loan": loan, "photo_form": DevicePhotoUploadForm()})


@borrower_required
def request_extension_view(request, loan_id: int):
    loan = get_object_or_404(Loan.objects.select_related("device__category"), pk=loan_id)
    if loan.borrower_id != request.user.id and not request.user.is_admin_role:
        raise PermissionDenied()

    if request.method == "POST":
        reason = request.POST.get("reason", "").strip()
        try:
            extra_days = int(request.POST.get("extra_days", "14"))
        except ValueError:
            extra_days = 14
        if not reason or extra_days < 1 or extra_days > 90:
            messages.error(request, "Please provide a reason and extra days between 1 and 90.")
        else:
            try:
                submit_extension_request(loan, reason=reason, extra_days=extra_days)
            except LoanError as exc:
                messages.error(request, str(exc))
            else:
                messages.success(request, "Extension request submitted for admin review.")
                return redirect("loans:my_loans")
    return render(request, "loans/request_extension.html", {"loan": loan})


@borrower_required
def waiting_list_view(request):
    entries = (
        WaitingList.objects.filter(borrower=request.user)
        .select_related("category", "assigned_device")
        .order_by("-created_at")
    )
    categories = DeviceCategory.objects.all()
    if request.method == "POST":
        category = get_object_or_404(DeviceCategory, pk=request.POST.get("category_id"))
        specs = request.POST.get("specs", "")
        try:
            entry = join_waiting_list(request.user, category, specs=specs)
        except LoanError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(
                request,
                f"You joined the waiting list for {category.name} at position #{entry.position}.",
            )
            return redirect("loans:waiting_list")

    return render(
        request,
        "loans/waiting_list.html",
        {"entries": entries, "categories": categories},
    )


@login_required
def confirm_waitlist_view(request, entry_id: int):
    entry = get_object_or_404(WaitingList.objects.select_related("assigned_device"), pk=entry_id)
    if request.method == "POST":
        try:
            loan = confirm_waiting_assignment(entry, request.user)
        except LoanError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Loan confirmed! '{loan.device.name}' is due on {loan.due_date.isoformat()}.")
            return redirect("loans:my_loans")
    return redirect("loans:waiting_list")
