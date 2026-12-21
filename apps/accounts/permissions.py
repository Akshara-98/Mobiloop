"""Role-based access control decorators for views."""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def role_required(*allowed_roles):
    """Ensure the authenticated user holds one of the allowed roles (superusers allowed for ADMIN)."""

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            user = request.user
            if user.role in allowed_roles or (user.is_superuser and "ADMIN" in allowed_roles):
                return view_func(request, *args, **kwargs)
            messages.error(request, "You do not have permission to access that page.")
            raise PermissionDenied("Insufficient role permissions.")

        return _wrapped

    return decorator


def donor_required(view_func):
    return role_required("DONOR", "BORROWER", "ADMIN")(view_func)


def borrower_required(view_func):
    return role_required("BORROWER", "DONOR", "ADMIN")(view_func)


def technician_required(view_func):
    return role_required("TECHNICIAN", "ADMIN")(view_func)


def admin_required(view_func):
    return role_required("ADMIN")(view_func)
