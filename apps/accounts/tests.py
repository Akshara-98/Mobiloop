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

class AdminSignupTests(TestCase):
    data = {
        "full_name": "Site Admin",
        "email": "admin@example.com",
        "password": "Str0ng-Pass-for-tests",
        "confirm_password": "Str0ng-Pass-for-tests",
    }

    def test_only_the_first_admin_can_sign_up(self):
        self.client.post(reverse("accounts:admin_register"), self.data)
        self.client.logout()
        resp = self.client.post(reverse("accounts:admin_register"), {**self.data, "email": "other@example.com"})
        self.assertContains(resp, "sign up is closed")
        self.assertEqual(User.objects.count(), 1)
        self.assertNotContains(self.client.get(reverse("accounts:login")), reverse("accounts:admin_register"))

    def test_cannot_take_over_an_existing_account(self):
        User.objects.create_user(email="admin@example.com", full_name="Donor", role=User.Role.DONOR)
        self.client.post(reverse("accounts:admin_register"), self.data)
        self.assertEqual(User.objects.get().role, User.Role.DONOR)

    def test_admin_signs_in_only_with_password(self):
        self.client.post(reverse("accounts:admin_register"), self.data)
        self.assertEqual(User.objects.get().role, User.Role.ADMIN)
        self.client.logout()
        self.client.post(reverse("accounts:login"), {"email": "admin@example.com"})
        self.assertNotIn("_auth_user_id", self.client.session)
        self.client.post(reverse("accounts:login"), {"email": "admin@example.com", "password": self.data["password"]})
        self.assertIn("_auth_user_id", self.client.session)
