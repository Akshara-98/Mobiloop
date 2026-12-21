"""Notification helper services (in-app + email)."""
import logging

from django.conf import settings
from django.core.mail import send_mail

from apps.accounts.models import User

from .models import Notification

logger = logging.getLogger(__name__)


def notify_user(
    user,
    message: str,
    notification_type: str = "GENERAL",
    send_email: bool = True,
    email_subject: str | None = None,
) -> Notification:
    note = Notification.objects.create(
        user=user,
        message=message,
        type=notification_type,
    )
    if send_email and user.email:
        try:
            send_mail(
                subject=email_subject or f"MobiLoop Update: {notification_type.replace('_', ' ').title()}",
                message=message,
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@mobiloop.local"),
                recipient_list=[user.email],
                fail_silently=True,
            )
        except Exception as exc:
            logger.warning("Failed sending notification email to %s: %s", user.email, exc)
    return note


def notify_roles(
    roles: list[str],
    message: str,
    notification_type: str = "GENERAL",
    email_subject: str | None = None,
    send_email: bool = True,
) -> int:
    users = User.objects.filter(role__in=roles, is_active=True)
    count = 0
    for u in users:
        notify_user(u, message, notification_type, send_email=send_email, email_subject=email_subject)
        count += 1
    return count
