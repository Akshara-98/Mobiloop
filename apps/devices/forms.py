"""Forms for device donation, photo uploads, inspections, and feedback."""
from django import forms
from django.core.exceptions import ValidationError

from .models import Device, Feedback, InspectionLog


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"class": "form-control", "accept": "image/jpeg,image/png,image/webp"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_clean = super().clean
        if isinstance(data, (list, tuple)):
            return [single_clean(d, initial) for d in data if d]
        return [single_clean(data, initial)] if data else []


class DeviceDonationForm(forms.ModelForm):
    photos = MultipleFileField(required=False, label="Device photos (up to 5, JPG/PNG/WEBP, max 5 MB each)")

    class Meta:
        model = Device
        fields = [
            "category",
            "name",
            "description",
            "condition",
            "size",
            "weight_capacity_kg",
            "height_min_cm",
            "height_max_cm",
            "city",
        ]
        widgets = {
            "category": forms.Select(attrs={"class": "form-select"}),
            "name": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g., Lightweight Folding Wheelchair"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Brand, accessories, any known wear..."}),
            "condition": forms.Select(attrs={"class": "form-select"}),
            "size": forms.Select(attrs={"class": "form-select"}),
            "weight_capacity_kg": forms.NumberInput(attrs={"class": "form-control", "step": "0.1", "placeholder": "e.g., 120"}),
            "height_min_cm": forms.NumberInput(attrs={"class": "form-control", "placeholder": "e.g., 150"}),
            "height_max_cm": forms.NumberInput(attrs={"class": "form-control", "placeholder": "e.g., 190"}),
            "city": forms.TextInput(attrs={"class": "form-control", "placeholder": "City"}),
        }

    def clean_photos(self):
        files = self.cleaned_data.get("photos") or []
        if len(files) > 5:
            raise ValidationError("Please upload at most 5 photos per donation.")
        return files


class DevicePhotoUploadForm(forms.Form):
    photos = MultipleFileField(required=True, label="Upload photos (max 5)")

    def clean_photos(self):
        files = self.cleaned_data.get("photos") or []
        if not files:
            raise ValidationError("Please select at least one photo.")
        if len(files) > 5:
            raise ValidationError("Maximum 5 photos per upload.")
        return files


class InspectionForm(forms.Form):
    cleaned = forms.BooleanField(required=False, label="Cleaned and sanitized")
    brakes_checked = forms.BooleanField(required=False, label="Brakes / locks checked and working")
    wheels_ok = forms.BooleanField(required=False, label="Wheels / tips / casters secure")
    frame_ok = forms.BooleanField(required=False, label="Frame intact (no cracks, severe rust, or bends)")
    repaired = forms.BooleanField(required=False, label="Minor repairs completed (if needed)")
    result = forms.ChoiceField(
        choices=InspectionLog.Result.choices,
        widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
    )
    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "Summary of condition, repairs, or reason for FAIL..."}),
    )


class FeedbackForm(forms.ModelForm):
    class Meta:
        model = Feedback
        fields = ["rating", "comment"]
        widgets = {
            "rating": forms.Select(
                choices=[(i, f"{i} Star{'s' if i > 1 else ''}") for i in range(5, 0, -1)],
                attrs={"class": "form-select"},
            ),
            "comment": forms.Textarea(attrs={"class": "form-control", "rows": 3, "placeholder": "How well did this device serve you?"}),
        }
