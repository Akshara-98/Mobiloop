from django.test import TestCase
from django.urls import reverse

from .models import BorrowerProfile, User


class AccountAuthTests(TestCase):
    def test_login_and_register_pages_render_without_google_oauth(self):
        login_resp = self.client.get(reverse("accounts:login"))
        self.assertEqual(login_resp.status_code, 200)
        self.assertNotContains(login_resp, "Continue with Google")

        reg_resp = self.client.get(reverse("accounts:register"))
        self.assertEqual(reg_resp.status_code, 200)
        self.assertNotContains(reg_resp, "Continue with Google")

    def test_register_and_login_and_logout(self):
        resp = self.client.post(
            reverse("accounts:register"),
            {"full_name": "Donor One", "email": "donor1@example.com", "role": "DONOR"},
        )
        self.assertRedirects(resp, reverse("devices:my_donations"))
        user = User.objects.get(email="donor1@example.com")
        self.assertEqual(user.role, User.Role.DONOR)

        logout_resp = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(logout_resp, reverse("dashboard:home"), fetch_redirect_response=False)

        login_resp = self.client.post(reverse("accounts:login"), {"email": "donor1@example.com"})
        self.assertRedirects(login_resp, reverse("devices:my_donations"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_borrower_registration_creates_profile(self):
        resp = self.client.post(
            reverse("accounts:register"),
            {"full_name": "Borrower One", "email": "borrower1@example.com", "role": "BORROWER"},
        )
        self.assertRedirects(resp, reverse("loans:my_loans"))
        user = User.objects.get(email="borrower1@example.com")
        self.assertTrue(BorrowerProfile.objects.filter(user=user).exists())
