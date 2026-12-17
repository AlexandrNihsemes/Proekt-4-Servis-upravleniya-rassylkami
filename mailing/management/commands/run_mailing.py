from django.core.management.base import BaseCommand
from django.utils import timezone

from mailing.models import Mailing
from mailing.services import send_mailing


class Command(BaseCommand):
    help = "Запускает рассылку по её ID: проверяет период и отправляет письма получателям."

    def add_arguments(self, parser):
        parser.add_argument("mailing_id", type=int, help="ID рассылки")

    def handle(self, *args, **options):
        mailing_id = options["mailing_id"]
        try:
            mailing = Mailing.objects.get(pk=mailing_id)
        except Mailing.DoesNotExist:
            self.stderr.write(self.style.ERROR(f"Рассылка #{mailing_id} не найдена."))
            return

        result = send_mailing(mailing)
        if not result.ok:
            self.stderr.write(self.style.ERROR(result.error))
            return

        self.stdout.write(
            self.style.SUCCESS(
                f"Рассылка #{mailing.pk}: успешно — {result.sent}, с ошибкой — {result.failed}. "
                f"Время: {timezone.now():%d.%m.%Y %H:%M:%S}."
            )
        )
