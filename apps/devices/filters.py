"""django-filter FilterSet for assistive device search and matching."""
import django_filters
from django import forms
from django.db.models import Q

from .models import Device, DeviceCategory


class DeviceFilter(django_filters.FilterSet):
    q = django_filters.CharFilter(method="filter_search", label="Search")
    category = django_filters.ModelChoiceFilter(
        queryset=DeviceCategory.objects.all(),
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
    size = django_filters.ChoiceFilter(
        choices=Device.Size.choices,
        widget=forms.Select(attrs={"class": "form-select form-select-sm"}),
    )
    min_weight_capacity = django_filters.NumberFilter(
        field_name="weight_capacity_kg",
        lookup_expr="gte",
        label="Min weight capacity (kg)",
        widget=forms.NumberInput(attrs={"class": "form-control form-control-sm", "placeholder": "e.g., 80"}),
    )
    height_cm = django_filters.NumberFilter(
        method="filter_height",
        label="Fits height (cm)",
        widget=forms.NumberInput(attrs={"class": "form-control form-control-sm", "placeholder": "e.g., 165"}),
    )
    city = django_filters.CharFilter(
        field_name="city",
        lookup_expr="icontains",
        widget=forms.TextInput(attrs={"class": "form-control form-control-sm", "placeholder": "City"}),
    )
    available_only = django_filters.BooleanFilter(
        method="filter_available",
        label="Available now only",
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
    )

    class Meta:
        model = Device
        fields = ["category", "size", "city"]

    def filter_search(self, queryset, name, value):
        if not value:
            return queryset
        return queryset.filter(
            Q(name__icontains=value)
            | Q(description__icontains=value)
            | Q(category__name__icontains=value)
        )

    def filter_height(self, queryset, name, value):
        if value is None:
            return queryset
        return queryset.filter(
            Q(height_min_cm__isnull=True) | Q(height_min_cm__lte=value),
            Q(height_max_cm__isnull=True) | Q(height_max_cm__gte=value),
        )

    def filter_available(self, queryset, name, value):
        if value:
            return queryset.filter(status=Device.Status.AVAILABLE)
        return queryset
