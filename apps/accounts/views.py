"""Account views for MobiLoop (no external OAuth)."""
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from .forms import AdminSignupForm, BorrowerProfileForm, CreateTechnicianForm
from .models import BorrowerProfile, User
from .permissions import role_required
from .services import create_technician_account, get_role_dashboard_url, normalize_email


def register_view(request):
    if request.user.is_authenticated:
        return redirect(get_role_dashboard_url(request.user))
    if request.method == "POST":
        email = normalize_email(request.POST.get("email", ""))
        full_name = (request.POST.get("full_name") or "").strip()
        role = request.POST.get("role", User.Role.BORROWER)
        if role not in (User.Role.DONOR, User.Role.BORROWER):
            role = User.Role.BORROWER
        if not email or not full_name:
            messages.error(request, "Full name and email are required.")
        elif User.objects.filter(email=email).exists():
            messages.error(request, "An account with this email already exists.")
        else:
            user = User.objects.create(
                email=email,
                full_name=full_name,
                role=role,
                is_active=True,
                is_verified=True,
            )
            user.set_unusable_password()
            user.save(update_fields=["password"])
            if role == User.Role.BORROWER:
                BorrowerProfile.objects.get_or_create(user=user)
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            messages.success(request, f"Welcome to MobiLoop, {user.full_name}!")
            return redirect(get_role_dashboard_url(user))
    return render(request, "accounts/register.html")


def _needs_password(user) -> bool:
    """Admin accounts, and any account that has a password, can't sign in with just an email."""
    return user.is_admin_role or user.is_staff or user.has_usable_password()


def _admin_exists() -> bool:
    """True once an admin has a password; from then on nobody else can sign up as admin."""
    admins = User.objects.filter(Q(role=User.Role.ADMIN) | Q(is_superuser=True), is_active=True)
    return any(admin.has_usable_password() for admin in admins)


def admin_register_view(request):
    """Create the site's single admin account. Closes as soon as it exists."""
    closed = _admin_exists()
    form = AdminSignupForm(request.POST or None)
    if request.method == "POST" and not closed and form.is_valid():
        user = form.save()
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, f"Admin account ready. Welcome, {user.full_name}!")
        return redirect("dashboard:admin_dashboard")
    return render(request, "accounts/admin_register.html", {"form": form, "closed": closed})


def login_view(request):
    if request.user.is_authenticated:
        return redirect(get_role_dashboard_url(request.user))
    next_url = request.GET.get("next", "") or request.POST.get("next", "")
    if request.method == "POST":
        email = normalize_email(request.POST.get("email", ""))
        password = request.POST.get("password", "")
        user = User.objects.filter(email=email, is_active=True).first()
        if not user:
            messages.error(request, "No active account found with that email.")
        elif _needs_password(user) and not user.check_password(password):
            messages.error(request, "This account needs its password. Enter the correct password to sign in.")
        else:
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            messages.success(request, f"Signed in as {user.full_name}.")
            if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                return redirect(next_url)
            return redirect(get_role_dashboard_url(user))
    return render(request, "accounts/login.html", {"next": next_url, "show_admin_signup": not _admin_exists()})


def logout_view(request):
    if request.method == "POST":
        logout(request)
        messages.info(request, "You have been signed out.")
        return redirect("dashboard:home")
    if not request.user.is_authenticated:
        return redirect("dashboard:home")
    return render(request, "accounts/logout_confirm.html")


@login_required
@role_required(User.Role.BORROWER, User.Role.ADMIN)
def borrower_profile_view(request):
    profile, _ = BorrowerProfile.objects.get_or_create(user=request.user)
    if request.method == "POST":
        form = BorrowerProfileForm(request.POST, request.FILES, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, "Borrower profile updated. Your documents are queued for admin review.")
            return redirect("accounts:borrower_profile")
    else:
        form = BorrowerProfileForm(instance=profile)
    return render(request, "accounts/borrower_profile.html", {"form": form, "profile": profile})


@login_required
@role_required(User.Role.ADMIN)
def admin_create_technician_view(request):
    if request.method == "POST":
        form = CreateTechnicianForm(request.POST)
        if form.is_valid():
            try:
                user = create_technician_account(
                    full_name=form.cleaned_data["full_name"],
                    email=form.cleaned_data["email"],
                    phone=form.cleaned_data["phone"],
                    skills=form.cleaned_data["skills"],
                )
                messages.success(
                    request,
                    f"Technician account created for {user.full_name} ({user.email}).",
                )
                return redirect("accounts:admin_create_technician")
            except ValidationError as exc:
                form.add_error(None, exc.message)
    else:
        form = CreateTechnicianForm()
    technicians = User.objects.filter(role=User.Role.TECHNICIAN).select_related("technician_profile")
    return render(request, "accounts/admin_create_technician.html", {"form": form, "technicians": technicians})
