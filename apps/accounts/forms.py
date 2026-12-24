"""Forms for passwordless registration, OTP verification, login, and profiles."""
import re

from django import forms
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import BorrowerProfile, User

PHONE_RE = re.compile(r"^\+?[0-9\-\s\(\)]{7,20}$")
ALLOWED_DOC_EXTS = (".pdf", ".jpg", ".jpeg", ".png", ".webp")
MAX_DOC_BYTES = 5 * 1024 * 1024


def validate_phone_number(value: str) -> str:
    cleaned = (value or "").strip()
    if not PHONE_RE.match(cleaned):
        raise ValidationError("Enter a valid phone number (7–20 digits, optional + or dashes).")
    return cleaned


def validate_private_document(file_obj):
    if not file_obj:
        return file_obj
    name = file_obj.name.lower()
    if not name.endswith(ALLOWED_DOC_EXTS):
        raise ValidationError("Allowed file types: PDF, JPG, PNG, or WEBP.")
    if file_obj.size > MAX_DOC_BYTES:
        raise ValidationError("File must be 5 MB or smaller.")
    return file_obj


class RegisterForm(forms.Form):
    SELF_REGISTER_ROLES = [
        (User.Role.BORROWER, "Borrower — I need to borrow a device"),
        (User.Role.DONOR, "Donor — I want to donate a device"),
    ]

    full_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Full name", "autocomplete": "name"}),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"class": "form-control", "placeholder": "you@example.com", "autocomplete": "email"}),
    )
    phone = forms.CharField(
        max_length=25,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "+1 555 234 5678", "autocomplete": "tel"}),
    )
    city = forms.CharField(
        max_length=100,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "City"}),
    )
    role = forms.ChoiceField(
        choices=SELF_REGISTER_ROLES,
        widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
    )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email=email).exists():
            raise ValidationError("An account with this email already exists. Try signing in instead.")
        return email

    def clean_phone(self):
        return validate_phone_number(self.cleaned_data["phone"])


class LoginEmailForm(forms.Form):
    email = forms.EmailField(
        widget=forms.EmailInput(
            attrs={"class": "form-control form-control-lg", "placeholder": "you@example.com", "autocomplete": "email"}
        ),
    )

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class OTPVerifyForm(forms.Form):
    code = forms.CharField(
        max_length=6,
        min_length=6,
        widget=forms.TextInput(
            attrs={
                "class": "form-control otp-input",
                "inputmode": "numeric",
                "autocomplete": "one-time-code",
                "maxlength": "6",
                "pattern": "[0-9]{6}",
                "placeholder": "000000",
                "aria-label": "6-digit verification code",
            }
        ),
    )

    def clean_code(self):
        code = self.cleaned_data["code"].strip()
        if not code.isdigit() or len(code) != 6:
            raise ValidationError("Please enter the 6-digit numeric code sent to your email.")
        return code


class CreateTechnicianForm(forms.Form):
    full_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Full name"}),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"class": "form-control", "placeholder": "tech@mobiloop.org"}),
    )
    phone = forms.CharField(
        max_length=25,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "+1 555 234 5678"}),
    )
    city = forms.CharField(
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "City"}),
    )
    skills = forms.CharField(
        max_length=255,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g., Wheelchairs, Brakes, Walkers"}),
    )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email=email).exists():
            raise ValidationError("A user with this email already exists.")
        return email

    def clean_phone(self):
        return validate_phone_number(self.cleaned_data["phone"])


class AdminSignupForm(forms.Form):
    full_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"class": "form-control", "autocomplete": "name"}))
    email = forms.EmailField(widget=forms.EmailInput(attrs={"class": "form-control", "autocomplete": "email"}))
    password = forms.CharField(
        help_text="At least 8 characters, not a common password.",
        widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}),
    )
    confirm_password = forms.CharField(widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "new-password"}))
    setup_code = forms.CharField(widget=forms.PasswordInput(attrs={"class": "form-control", "autocomplete": "off"}))

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean(self):
        data = super().clean()
        email, password = data.get("email"), data.get("password")
        existing = User.objects.filter(email=email).first() if email else None
        # An admin that never had a password may set one; other accounts can't be taken over
        if existing and (existing.role != User.Role.ADMIN or existing.has_usable_password()):
            self.add_error("email", "An account with this email already exists.")
        if password:
            if password != data.get("confirm_password"):
                self.add_error("confirm_password", "The passwords don't match.")
            try:
                validate_password(password, User(email=email or "", full_name=data.get("full_name", "")))
            except ValidationError as exc:
                self.add_error("password", exc)
        return data

    def save(self) -> User:
        data = self.cleaned_data
        user = User.objects.filter(email=data["email"]).first() or User(email=data["email"])
        user.full_name = data["full_name"]
        user.role = User.Role.ADMIN
        user.is_active = user.is_verified = True
        user.set_password(data["password"])
        user.save()
        return user


class BorrowerProfileForm(forms.ModelForm):
    class Meta:
        model = BorrowerProfile
        fields = ["id_document", "prescription_document", "height_cm", "weight_kg"]
        widgets = {
            "id_document": forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".pdf,.jpg,.jpeg,.png,.webp"}),
            "prescription_document": forms.ClearableFileInput(attrs={"class": "form-control", "accept": ".pdf,.jpg,.jpeg,.png,.webp"}),
            "height_cm": forms.NumberInput(attrs={"class": "form-control", "placeholder": "e.g., 170"}),
            "weight_kg": forms.NumberInput(attrs={"class": "form-control", "step": "0.1", "placeholder": "e.g., 68.5"}),
        }

    def clean_id_document(self):
        return validate_private_document(self.cleaned_data.get("id_document"))

    def clean_prescription_document(self):
        return validate_private_document(self.cleaned_data.get("prescription_document"))
