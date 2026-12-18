import io
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from mailing.models import Mailing, Message, Recipient, SendAttempt

User = get_user_model()


class RunMailingCommandTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="cmd@example.com", password="StrongPass123!")
        self.message = Message.objects.create(subject="Тема", body="Текст", owner=self.user)
        self.recipient = Recipient.objects.create(
            email="cmd-recipient@example.com", full_name="Получатель", owner=self.user
        )

    def test_command_sends_active_mailing(self):
        now = timezone.now()
        mailing = Mailing.objects.create(
            owner=self.user,
            message=self.message,
            start_time=now - timedelta(minutes=1),
            end_time=now + timedelta(minutes=5),
        )
        mailing.recipients.set([self.recipient])

        stdout = io.StringIO()
        call_command("run_mailing", mailing.pk, stdout=stdout)

        self.assertIn("успешно — 1", stdout.getvalue())
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            SendAttempt.objects.filter(mailing=mailing, status=SendAttempt.Status.SUCCESS).count(), 1
        )

    def test_command_reports_error_for_inactive_mailing(self):
        now = timezone.now()
        mailing = Mailing.objects.create(
            owner=self.user,
            message=self.message,
            start_time=now + timedelta(hours=1),
            end_time=now + timedelta(hours=2),
        )

        stderr = io.StringIO()
        call_command("run_mailing", mailing.pk, stdout=io.StringIO(), stderr=stderr)

        self.assertIn("не началась", stderr.getvalue())
        self.assertEqual(SendAttempt.objects.filter(mailing=mailing).count(), 0)
