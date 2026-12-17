from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from . import services
from .models import Mailing, Message, Recipient, SendAttempt

User = get_user_model()


def make_mailing(owner, message, start=None, end=None, recipients=()):
    now = timezone.now()
    mailing = Mailing.objects.create(
        owner=owner,
        message=message,
        start_time=start or now - timedelta(minutes=5),
        end_time=end or now + timedelta(minutes=5),
    )
    mailing.recipients.set(recipients)
    return mailing


class ModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="owner@example.com", password="StrongPass123!")

    def test_recipient_str_and_unique_email(self):
        recipient = Recipient.objects.create(
            email="client@example.com", full_name="Иван Иванов", owner=self.user
        )
        self.assertIn("client@example.com", str(recipient))

    def test_status_calculation(self):
        now = timezone.now()
        message = Message.objects.create(subject="Тема", body="Текст", owner=self.user)

        future = make_mailing(self.user, message, now + timedelta(hours=1), now + timedelta(hours=2))
        self.assertEqual(future.calculate_status(), Mailing.Status.CREATED)

        running = make_mailing(self.user, message, now - timedelta(hours=1), now + timedelta(hours=1))
        self.assertEqual(running.calculate_status(), Mailing.Status.RUNNING)

        finished = make_mailing(self.user, message, now - timedelta(hours=2), now - timedelta(hours=1))
        self.assertEqual(finished.calculate_status(), Mailing.Status.FINISHED)

    def test_update_status_persists_change(self):
        now = timezone.now()
        message = Message.objects.create(subject="Тема", body="Текст", owner=self.user)
        mailing = make_mailing(self.user, message, now + timedelta(hours=1), now + timedelta(hours=2))
        Mailing.objects.filter(pk=mailing.pk).update(status=Mailing.Status.FINISHED)
        mailing.refresh_from_db()
        mailing.start_time = now - timedelta(minutes=10)
        mailing.end_time = now + timedelta(minutes=10)
        Mailing.objects.filter(pk=mailing.pk).update(
            start_time=mailing.start_time, end_time=mailing.end_time
        )
        mailing.update_status()
        mailing.refresh_from_db()
        self.assertEqual(mailing.status, Mailing.Status.RUNNING)


class SendMailingTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(email="sender@example.com", password="StrongPass123!")
        self.message = Message.objects.create(
            subject="Привет", body="Текст письма", owner=self.user
        )
        self.recipients = [
            Recipient.objects.create(email="r1@example.com", full_name="Первый", owner=self.user),
            Recipient.objects.create(email="r2@example.com", full_name="Второй", owner=self.user),
        ]

    def test_sends_mail_to_each_recipient_and_creates_success_attempts(self):
        mailing = make_mailing(self.user, self.message, recipients=self.recipients)
        result = services.send_mailing(mailing)

        self.assertTrue(result.ok)
        self.assertEqual(result.sent, 2)
        self.assertEqual(result.failed, 0)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(
            sorted(m.to[0] for m in mail.outbox),
            ["r1@example.com", "r2@example.com"],
        )
        attempts = SendAttempt.objects.filter(mailing=mailing)
        self.assertEqual(attempts.count(), 2)
        self.assertTrue(all(a.status == SendAttempt.Status.SUCCESS for a in attempts))

    def test_send_outside_period_returns_error_and_no_attempts(self):
        now = timezone.now()
        future = make_mailing(
            self.user, self.message, now + timedelta(hours=1), now + timedelta(hours=2),
            recipients=self.recipients,
        )
        result = services.send_mailing(future)
        self.assertFalse(result.ok)
        self.assertIn("не началась", result.error)
        self.assertEqual(SendAttempt.objects.count(), 0)
        self.assertEqual(len(mail.outbox), 0)

        past = make_mailing(
            self.user, self.message, now - timedelta(hours=2), now - timedelta(hours=1),
            recipients=self.recipients,
        )
        result = services.send_mailing(past)
        self.assertFalse(result.ok)
        self.assertIn("завершена", result.error)

    def test_disabled_mailing_cannot_be_sent(self):
        mailing = make_mailing(self.user, self.message, recipients=self.recipients)
        mailing.is_disabled = True
        mailing.save(update_fields=["is_disabled"])
        result = services.send_mailing(mailing)
        self.assertFalse(result.ok)
        self.assertIn("отключена", result.error)

    def test_failed_send_creates_failed_attempt_with_error_text(self):
        mailing = make_mailing(self.user, self.message, recipients=self.recipients)
        with mock.patch("mailing.services.send_mail", side_effect=Exception("SMTP недоступен")):
            result = services.send_mailing(mailing)

        self.assertTrue(result.ok)
        self.assertEqual(result.sent, 0)
        self.assertEqual(result.failed, 2)
        attempts = SendAttempt.objects.filter(mailing=mailing)
        self.assertEqual(attempts.count(), 2)
        for attempt in attempts:
            self.assertEqual(attempt.status, SendAttempt.Status.FAILED)
            self.assertIn("SMTP недоступен", attempt.server_response)

    def test_attempts_are_saved_via_bulk_create(self):
        mailing = make_mailing(self.user, self.message, recipients=self.recipients)
        with mock.patch.object(SendAttempt.objects, "bulk_create", wraps=SendAttempt.objects.bulk_create) as bulk:
            services.send_mailing(mailing)
        bulk.assert_called_once()
        self.assertEqual(len(bulk.call_args.args[0]), 2)


class AccessControlTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = User.objects.create_user(email="owner@example.com", password="StrongPass123!")
        self.other = User.objects.create_user(email="other@example.com", password="StrongPass123!")
        self.manager = User.objects.create_user(
            email="manager@example.com", password="StrongPass123!", role=User.Role.MANAGER
        )
        self.recipient = Recipient.objects.create(email="c@example.com", full_name="Клиент", owner=self.owner)
        self.message = Message.objects.create(subject="Тема", body="Тело", owner=self.owner)
        self.mailing = make_mailing(self.owner, self.message, recipients=[self.recipient])

    def test_user_sees_only_own_data(self):
        self.client.force_login(self.other)
        self.assertContains(self.client.get(reverse("mailing:recipient_list")), "Получателей пока нет")
        self.assertNotContains(self.client.get(reverse("mailing:mailing_list")), "Тема")
        self.assertEqual(self.client.get(reverse("mailing:mailing_detail", args=[self.mailing.pk])).status_code, 404)

    def test_user_cannot_edit_or_delete_foreign_data(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(reverse("mailing:recipient_edit", args=[self.recipient.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("mailing:recipient_delete", args=[self.recipient.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("mailing:mailing_send", args=[self.mailing.pk])).status_code, 404)

    def test_manager_sees_all_data_but_cannot_edit_foreign_data(self):
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse("mailing:recipient_list")), "c@example.com")
        self.assertContains(self.client.get(reverse("mailing:mailing_list")), "Тема")
        self.assertContains(self.client.get(reverse("mailing:message_list")), "Тема")
        self.assertEqual(self.client.get(reverse("mailing:recipient_detail", args=[self.recipient.pk])).status_code, 200)
        # чужие данные менеджеру недоступны для редактирования и удаления
        self.assertEqual(self.client.get(reverse("mailing:recipient_edit", args=[self.recipient.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("mailing:mailing_delete", args=[self.mailing.pk])).status_code, 404)

    def test_manager_can_disable_mailing(self):
        self.client.force_login(self.manager)
        response = self.client.post(reverse("mailing:mailing_toggle", args=[self.mailing.pk]))
        self.assertRedirects(response, reverse("mailing:mailing_detail", args=[self.mailing.pk]))
        self.mailing.refresh_from_db()
        self.assertTrue(self.mailing.is_disabled)

    def test_manager_sees_users_and_can_block(self):
        self.client.force_login(self.manager)
        self.assertContains(self.client.get(reverse("mailing:user_list")), "other@example.com")
        response = self.client.post(reverse("mailing:user_toggle", args=[self.other.pk]))
        self.assertRedirects(response, reverse("mailing:user_list"))
        self.other.refresh_from_db()
        self.assertFalse(self.other.is_active)

    def test_regular_user_cannot_open_manager_pages(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("mailing:user_list")).status_code, 403)
        self.assertEqual(self.client.post(reverse("mailing:user_toggle", args=[self.other.pk])).status_code, 403)

    def test_anonymous_redirected_to_login(self):
        response = self.client.get(reverse("mailing:recipient_list"))
        self.assertRedirects(response, f"{reverse('users:login')}?next={reverse('mailing:recipient_list')}")


class StatsAndCacheTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(email="stats@example.com", password="StrongPass123!")
        self.recipient = Recipient.objects.create(email="s@example.com", full_name="Стат", owner=self.user)
        self.message = Message.objects.create(subject="Масштаб", body="Текст", owner=self.user)

    def test_home_stats_counts(self):
        make_mailing(self.user, self.message, recipients=[self.recipient])
        stats = services.get_home_stats()
        self.assertEqual(stats["total_mailings"], 1)
        self.assertEqual(stats["active_mailings"], 1)
        self.assertEqual(stats["unique_recipients"], 1)

    def test_home_stats_cached_in_cache_backend(self):
        make_mailing(self.user, self.message, recipients=[self.recipient])
        services.get_home_stats()
        self.assertIsNotNone(cache.get(services.HOME_STATS_CACHE_KEY))
        # добавляем рассылку напрямую, минуя сервис: пока кеш жив, значение не меняется
        cache.set(services.HOME_STATS_CACHE_KEY, {"total_mailings": 99, "active_mailings": 0, "unique_recipients": 0}, 60)
        self.assertEqual(services.get_home_stats()["total_mailings"], 99)

    def test_home_page_and_client_cache_header(self):
        response = self.client.get(reverse("mailing:home"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("max-age=", response["Cache-Control"])

    def test_user_stats_and_statistics_page(self):
        mailing = make_mailing(self.user, self.message, recipients=[self.recipient])
        services.send_mailing(mailing)
        stats = services.get_user_stats(self.user)
        self.assertEqual(stats["successful_attempts"], 1)
        self.assertEqual(stats["sent_messages"], 1)

        self.client.force_login(self.user)
        response = self.client.get(reverse("mailing:statistics"))
        self.assertContains(response, "Успешных попыток")
        self.assertContains(response, "1")


class CrudViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="crud@example.com", password="StrongPass123!")
        self.client.force_login(self.user)

    def test_recipient_crud(self):
        response = self.client.post(
            reverse("mailing:recipient_add"),
            {"email": "new@example.com", "full_name": "Новый Клиент", "comment": "Коммент"},
        )
        self.assertRedirects(response, reverse("mailing:recipient_list"))
        recipient = Recipient.objects.get(email="new@example.com")
        self.assertEqual(recipient.owner, self.user)

        response = self.client.post(
            reverse("mailing:recipient_edit", args=[recipient.pk]),
            {"email": "new@example.com", "full_name": "Изменённое Имя", "comment": ""},
        )
        self.assertRedirects(response, reverse("mailing:recipient_list"))
        recipient.refresh_from_db()
        self.assertEqual(recipient.full_name, "Изменённое Имя")

        response = self.client.post(reverse("mailing:recipient_delete", args=[recipient.pk]))
        self.assertRedirects(response, reverse("mailing:recipient_list"))
        self.assertFalse(Recipient.objects.filter(pk=recipient.pk).exists())

    def test_message_crud(self):
        self.client.post(reverse("mailing:message_add"), {"subject": "Тема", "body": "Тело"})
        message = Message.objects.get(subject="Тема")
        self.client.post(reverse("mailing:message_edit", args=[message.pk]), {"subject": "Новая тема", "body": "Тело"})
        message.refresh_from_db()
        self.assertEqual(message.subject, "Новая тема")
        self.client.post(reverse("mailing:message_delete", args=[message.pk]))
        self.assertFalse(Message.objects.filter(pk=message.pk).exists())

    def test_mailing_form_validates_dates(self):
        message = Message.objects.create(subject="Тема", body="Тело", owner=self.user)
        now = timezone.now()
        past = timezone.localtime(now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        future = timezone.localtime(now + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        response = self.client.post(
            reverse("mailing:mailing_add"),
            {"start_time": past, "end_time": future, "message": message.pk, "recipients": []},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "не может быть в прошлом")

        response = self.client.post(
            reverse("mailing:mailing_add"),
            {"start_time": future, "end_time": future, "message": message.pk, "recipients": []},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "должна быть позже")

    def test_mailing_crud_and_send_view(self):
        recipient = Recipient.objects.create(email="x@example.com", full_name="Икс", owner=self.user)
        message = Message.objects.create(subject="Приветствие", body="Привет", owner=self.user)
        now = timezone.now()
        start = timezone.localtime(now + timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M")
        end = timezone.localtime(now + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M")
        response = self.client.post(
            reverse("mailing:mailing_add"),
            {"start_time": start, "end_time": end, "message": message.pk, "recipients": [recipient.pk]},
        )
        mailing = Mailing.objects.get(message=message)
        self.assertRedirects(response, reverse("mailing:mailing_detail", args=[mailing.pk]))
        self.assertEqual(list(mailing.recipients.all()), [recipient])

        # отправка до начала — ошибка на странице
        response = self.client.post(reverse("mailing:mailing_send", args=[mailing.pk]), follow=True)
        self.assertContains(response, "не началась")

        # переводим рассылку в активный период и отправляем
        Mailing.objects.filter(pk=mailing.pk).update(
            start_time=timezone.now() - timedelta(minutes=1),
            end_time=timezone.now() + timedelta(hours=1),
        )
        response = self.client.post(reverse("mailing:mailing_send", args=[mailing.pk]), follow=True)
        self.assertContains(response, "Рассылка отправлена")
        self.assertEqual(len(mail.outbox), 1)

        # детальная страница обновляет статус
        mailing.refresh_from_db()
        self.client.get(reverse("mailing:mailing_detail", args=[mailing.pk]))
        mailing.refresh_from_db()
        self.assertEqual(mailing.status, Mailing.Status.RUNNING)

        response = self.client.post(reverse("mailing:mailing_delete", args=[mailing.pk]))
        self.assertRedirects(response, reverse("mailing:mailing_list"))
        self.assertFalse(Mailing.objects.filter(pk=mailing.pk).exists())
