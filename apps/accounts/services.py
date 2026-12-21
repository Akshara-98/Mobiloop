"""Account management services for MobiLoop."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse

from .models import BorrowerProfile, TechnicianProfile, User


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def get_role_dashboard_url(user: User) -> str:
    if user.role == User.Role.DONOR:
        return reverse("devices:my_donations")
    if user.role == User.Role.BORROWER:
        return reverse("loans:my_loans")
    if user.role == User.Role.TECHNICIAN:
        return reverse("devices:inspection_queue")
    if user.role == User.Role.ADMIN or user.is_superuser:
        return reverse("dashboard:admin_dashboard")
    return reverse("dashboard:home")


@transaction.atomic
def create_technician_account(*, full_name: str, email: str, phone: str = "", skills: str = "") -> User:
    email = normalize_email(email)
    if User.objects.filter(email=email).exists():
        raise ValidationError("A user with this email already exists.")
    user = User.objects.create(
        email=email,
        full_name=full_name.strip(),
        phone=phone.strip(),
        role=User.Role.TECHNICIAN,
        is_active=True,
        is_verified=True,
    )
    user.set_unusable_password()
    user.save(update_fields=["password"])
    TechnicianProfile.objects.create(user=user, skills=skills.strip(), is_active=True)
    return user
