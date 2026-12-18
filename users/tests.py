import re
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

User = get_user_model()


class RegistrationLoginTests(TestCase):
    def test_register_creates_inactive_user_and_sends_activation(self):
        response = self.client.post(
            reverse("users:register"),
            {
                "email": "new@example.com",
                "first_name": "Иван",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
            },
        )
        self.assertRedirects(response, reverse("users:login"))
        user = User.objects.get(email="new@example.com")
        self.assertFalse(user.is_active)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Подтвердите ваш e-mail", mail.outbox[0].subject)
        self.assertIn("/users/activate/", mail.outbox[0].body)

    def test_activation_link_activates_user_and_allows_login(self):
        self.client.post(
            reverse("users:register"),
            {
                "email": "confirm@example.com",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
            },
        )
        body = mail.outbox[0].body
        link = re.search(r"http://testserver(/users/activate/\S+)", body).group(1)
        response = self.client.get(link)
        self.assertRedirects(response, reverse("users:login"))
        user = User.objects.get(email="confirm@example.com")
        self.assertTrue(user.is_active)
        # приветственное письмо после подтверждения
        self.assertTrue(any("Добро пожаловать" in msg.subject for msg in mail.outbox))

        login = self.client.post(
            reverse("users:login"),
            {"username": "confirm@example.com", "password": "StrongPass123!"},
        )
        self.assertRedirects(login, reverse("mailing:home"))

    def test_inactive_user_cannot_login(self):
        User.objects.create_user(
            email="inactive@example.com", password="StrongPass123!", is_active=False
        )
        response = self.client.post(
            reverse("users:login"),
            {"username": "inactive@example.com", "password": "StrongPass123!"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "не активирована")

    def test_logout_requires_post(self):
        user = User.objects.create_user(email="logout@example.com", password="StrongPass123!", is_active=True)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("users:logout")).status_code, 405)
        response = self.client.post(reverse("users:logout"))
        self.assertRedirects(response, reverse("mailing:home"))

    def test_password_reset_changes_password(self):
        user = User.objects.create_user(email="reset@example.com", password="OldPass123!", is_active=True)
        response = self.client.post(reverse("users:password_reset"), {"email": user.email})
        self.assertRedirects(response, reverse("users:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

        body = mail.outbox[0].body
        match = re.search(r"/users/reset/([^/]+)/([^/]+)/", body)
        self.assertIsNotNone(match)
        uidb64, token = match.groups()

        confirm_url = reverse(
            "users:password_reset_confirm", kwargs={"uidb64": uidb64, "token": token}
        )
        response = self.client.get(confirm_url, follow=True)
        set_url = response.redirect_chain[-1][0]
        response = self.client.post(
            set_url,
            {"new_password1": "NewPass456!", "new_password2": "NewPass456!"},
        )
        self.assertRedirects(response, reverse("users:password_reset_complete"))
        user.refresh_from_db()
        self.assertTrue(user.check_password("NewPass456!"))

    def test_duplicate_email_rejected(self):
        User.objects.create_user(email="dup@example.com", password="StrongPass123!")
        response = self.client.post(
            reverse("users:register"),
            {
                "email": "dup@example.com",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(email="dup@example.com").count(), 1)


class UserModelTests(TestCase):
    def test_email_is_username_field(self):
        self.assertEqual(User.USERNAME_FIELD, "email")

    def test_manager_role_helper(self):
        manager = User.objects.create_user(email="m@example.com", role=User.Role.MANAGER)
        user = User.objects.create_user(email="u@example.com")
        self.assertTrue(manager.is_manager)
        self.assertFalse(user.is_manager)

    def test_dates_helpers_available(self):
        # Проверка, что timezone доступен и не ломает тесты (минимальная дымовая проверка)
        self.assertLess(timezone.now() - timedelta(hours=1), timezone.now())
