"""Tests for borrower approval, atomic loans, extensions, waiting list, and reminders."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import BorrowerProfile, User
from apps.devices.models import Device, DeviceCategory

from .models import Loan, WaitingList
from .services import (
    LoanError,
    auto_assign_available_device,
    confirm_waiting_assignment,
    create_loan_atomic,
    expire_stale_waiting_assignments,
    join_waiting_list,
    run_loan_reminders,
    submit_extension_request,
)


class LoanAndWaitlistTests(TestCase):
    def setUp(self):
        self.cat = DeviceCategory.objects.create(name="Walkers", slug="walkers", default_loan_days=30, max_extensions=2)
        self.donor = User.objects.create_user(email="donor@t.com", full_name="Donor", role=User.Role.DONOR, is_active=True, is_verified=True)
        self.b1 = User.objects.create_user(email="b1@t.com", full_name="Borrower 1", role=User.Role.BORROWER, is_active=True, is_verified=True)
        BorrowerProfile.objects.create(user=self.b1, approval_status=BorrowerProfile.ApprovalStatus.APPROVED)
        self.b2 = User.objects.create_user(email="b2@t.com", full_name="Borrower 2", role=User.Role.BORROWER, is_active=True, is_verified=True)
        BorrowerProfile.objects.create(user=self.b2, approval_status=BorrowerProfile.ApprovalStatus.APPROVED)
        self.unapproved = User.objects.create_user(email="bu@t.com", full_name="Unapproved", role=User.Role.BORROWER, is_active=True, is_verified=True)
        BorrowerProfile.objects.create(user=self.unapproved, approval_status=BorrowerProfile.ApprovalStatus.PENDING)
        self.device = Device.objects.create(category=self.cat, donor=self.donor, name="Walker 1", status=Device.Status.AVAILABLE)

    def test_borrower_can_request_without_admin_approval(self):
        loan = create_loan_atomic(self.device.pk, self.unapproved)
        self.assertEqual(loan.status, Loan.Status.ACTIVE)

    def test_double_booking_prevented(self):
        loan = create_loan_atomic(self.device.pk, self.b1)
        self.assertEqual(loan.status, Loan.Status.ACTIVE)
        with self.assertRaises(LoanError):
            create_loan_atomic(self.device.pk, self.b2)

    def test_extension_auto_denied_when_waiting_list_has_people(self):
        loan = create_loan_atomic(self.device.pk, self.b1)
        join_waiting_list(self.b2, self.cat)
        with self.assertRaises(LoanError):
            submit_extension_request(loan, "Need extra time", 14)

    def test_waiting_list_auto_assign_and_expiry(self):
        loan = create_loan_atomic(self.device.pk, self.b1)
        entry = join_waiting_list(self.b2, self.cat)
        self.device.status = Device.Status.AVAILABLE
        self.device.save(update_fields=["status"])
        loan.status = Loan.Status.RETURNED
        loan.save(update_fields=["status"])

        assigned = auto_assign_available_device(self.device.pk)
        self.assertEqual(assigned.pk, entry.pk)
        self.assertEqual(assigned.status, WaitingList.Status.ASSIGNED)

        # Expire stale reservation
        WaitingList.objects.filter(pk=entry.pk).update(expires_at=timezone.now() - timedelta(hours=1))
        expired_count = expire_stale_waiting_assignments()
        self.assertEqual(expired_count, 1)
        entry.refresh_from_db()
        self.assertEqual(entry.status, WaitingList.Status.CANCELLED)

    def test_reminders_and_overdue(self):
        loan = create_loan_atomic(self.device.pk, self.b1)
        loan.due_date = timezone.localdate() - timedelta(days=1)
        loan.save(update_fields=["due_date"])
        stats = run_loan_reminders()
        self.assertEqual(stats["overdue"], 1)
        loan.refresh_from_db()
        self.assertEqual(loan.status, Loan.Status.OVERDUE)
