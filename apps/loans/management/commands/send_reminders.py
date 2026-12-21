"""Fallback management command to send loan reminders without Celery."""
from django.core.management.base import BaseCommand

from apps.loans.services import expire_stale_waiting_assignments, run_loan_reminders
from apps.transfers.services import expire_stale_transfers


class Command(BaseCommand):
    help = "Run daily loan return reminders and expire stale waitlist/transfer offers (no Celery required)."

    def handle(self, *args, **options):
        stats = run_loan_reminders()
        wl_expired = expire_stale_waiting_assignments()
        tr_expired = expire_stale_transfers()
        self.stdout.write(
            self.style.SUCCESS(
                f"Reminders sent: {stats} | Waitlist expired: {wl_expired} | Transfers expired: {tr_expired}"
            )
        )
