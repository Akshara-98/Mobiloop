from celery import shared_task

from .services import auto_assign_available_device, expire_stale_waiting_assignments, run_loan_reminders


@shared_task
def send_loan_reminders():
    return run_loan_reminders()


@shared_task
def expire_stale_waiting_assignments_task():
    return expire_stale_waiting_assignments()


# Alias matching CELERY_BEAT_SCHEDULE
@shared_task(name="apps.loans.tasks.expire_stale_waiting_assignments")
def expire_stale_waiting_assignments_beat():
    return expire_stale_waiting_assignments()


@shared_task
def assign_device_to_waitlist(device_id: int):
    entry = auto_assign_available_device(device_id)
    return entry.pk if entry else None
