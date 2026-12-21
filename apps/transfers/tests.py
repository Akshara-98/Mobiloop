"""Tests for early return (CENTER), direct handover (DIRECT), code hashing, 3-transfer flag, and expiry."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import BorrowerProfile, User
from apps.devices.models import Device, DeviceCategory
from apps.loans.models import Loan
from apps.loans.services import create_loan_atomic

from .models import TransferRequest
from .services import TransferError, confirm_direct_handover, expire_stale_transfers, initiate_transfer


class TransferServicesTests(TestCase):
    def setUp(self):
        self.cat = DeviceCategory.objects.create(name="Crutches", slug="crutches", default_loan_days=30, max_extensions=2)
        self.donor = User.objects.create_user(email="d@tr.com", full_name="Donor", role=User.Role.DONOR, is_active=True, is_verified=True)
        self.a = User.objects.create_user(email="a@tr.com", full_name="Borrower A", role=User.Role.BORROWER, is_active=True, is_verified=True)
        self.b = User.objects.create_user(email="b@tr.com", full_name="Borrower B", role=User.Role.BORROWER, is_active=True, is_verified=True)
        BorrowerProfile.objects.create(user=self.a, approval_status=BorrowerProfile.ApprovalStatus.APPROVED)
        BorrowerProfile.objects.create(user=self.b, approval_status=BorrowerProfile.ApprovalStatus.APPROVED)
        self.device = Device.objects.create(category=self.cat, donor=self.donor, name="Crutch Pair", status=Device.Status.AVAILABLE)

    def test_direct_handover_confirm_and_three_transfer_flag(self):
        loan = create_loan_atomic(self.device.pk, self.a)
        senders = [self.a, self.b, self.a]
        receivers = [self.b, self.a, self.b]

        for step, (src, dst) in enumerate(zip(senders, receivers), start=1):
            tr, code = initiate_transfer(loan, src, TransferRequest.Method.DIRECT, to_user=dst)
            self.assertEqual(len(code), 6)
            self.assertNotEqual(tr.otp_code_hash, code)

            # Wrong code fails
            with self.assertRaises(TransferError):
                confirm_direct_handover(tr, dst, "000000" if code != "000000" else "999999")

            new_loan = confirm_direct_handover(tr, dst, code)
            loan.refresh_from_db()
            self.assertEqual(loan.status, Loan.Status.TRANSFERRED)
            self.device.refresh_from_db()
            self.assertEqual(self.device.times_transferred, step)
            loan = new_loan

        self.assertTrue(self.device.needs_attention)
        self.assertIn("Mandatory re-inspection", self.device.needs_attention_reason)

    def test_direct_handover_expiry_keeps_device_with_sender(self):
        loan = create_loan_atomic(self.device.pk, self.a)
        tr, _ = initiate_transfer(loan, self.a, TransferRequest.Method.DIRECT, to_user=self.b)
        TransferRequest.objects.filter(pk=tr.pk).update(expires_at=timezone.now() - timedelta(hours=1))

        expired = expire_stale_transfers()
        self.assertEqual(expired, 1)
        tr.refresh_from_db()
        self.device.refresh_from_db()
        self.assertEqual(tr.status, TransferRequest.Status.EXPIRED)
        self.assertEqual(self.device.status, Device.Status.LENT)
