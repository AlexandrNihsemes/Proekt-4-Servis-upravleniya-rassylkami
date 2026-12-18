"""Сервисный слой рассылок: отправка, проверка периода и статистика с кешированием."""

from dataclasses import dataclass

from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.utils import timezone

from .models import Mailing, Recipient, SendAttempt

HOME_STATS_CACHE_KEY = "mailing:home_stats"
USER_STATS_CACHE_KEY = "mailing:user_stats:{user_id}"


@dataclass
class SendResult:
    ok: bool
    sent: int = 0
    failed: int = 0
    error: str | None = None


def can_send_mailing(mailing: Mailing) -> str | None:
    """Возвращает текст ошибки, если рассылку сейчас отправлять нельзя."""
    now = timezone.now()
    if mailing.is_disabled:
        return "Рассылка отключена менеджером и не может быть отправлена."
    if now < mailing.start_time:
        return "Рассылка ещё не началась: текущее время раньше даты начала."
    if now > mailing.end_time:
        return "Рассылка завершена: текущее время позже даты окончания."
    return None


def send_mailing(mailing: Mailing) -> SendResult:
    """
    Отправляет рассылку всем её получателям.

    Попытки отправки накапливаются и сохраняются одним batch-запросом (bulk_create).
    """
    error = can_send_mailing(mailing)
    if error is not None:
        return SendResult(ok=False, error=error)

    attempts: list[SendAttempt] = []
    sent = 0
    failed = 0
    subject = mailing.message.subject
    body = mailing.message.body

    for recipient in mailing.recipients.all():
        try:
            send_mail(
                subject=subject,
                message=body,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[recipient.email],
                fail_silently=False,
            )
        except Exception as exc:  # noqa: BLE001 - фиксируем любую ошибку почтового сервера
            failed += 1
            attempts.append(
                SendAttempt(
                    mailing=mailing,
                    status=SendAttempt.Status.FAILED,
                    server_response=str(exc),
                )
            )
        else:
            sent += 1
            attempts.append(
                SendAttempt(
                    mailing=mailing,
                    status=SendAttempt.Status.SUCCESS,
                    server_response="Письмо отправлено успешно",
                )
            )

    if attempts:
        SendAttempt.objects.bulk_create(attempts)

    invalidate_user_stats(mailing.owner_id)
    invalidate_home_stats()
    return SendResult(ok=True, sent=sent, failed=failed)


def invalidate_home_stats() -> None:
    cache.delete(HOME_STATS_CACHE_KEY)


def invalidate_user_stats(user_id: int) -> None:
    cache.delete(USER_STATS_CACHE_KEY.format(user_id=user_id))


def get_home_stats() -> dict:
    """Показатели главной страницы; результат кешируется."""
    stats = cache.get(HOME_STATS_CACHE_KEY)
    if stats is None:
        Mailing.refresh_statuses()
        now = timezone.now()
        stats = {
            "total_mailings": Mailing.objects.count(),
            "active_mailings": Mailing.objects.filter(
                status=Mailing.Status.RUNNING,
                start_time__lte=now,
                end_time__gte=now,
                is_disabled=False,
            ).count(),
            "unique_recipients": Recipient.objects.count(),
        }
        cache.set(HOME_STATS_CACHE_KEY, stats, settings.CACHE_TTL_STATS)
    return stats


def get_user_stats(user) -> dict:
    """Статистика по рассылкам пользователя; результат кешируется."""
    key = USER_STATS_CACHE_KEY.format(user_id=user.pk)
    stats = cache.get(key)
    if stats is None:
        mailings = Mailing.objects.filter(owner=user)
        attempts = SendAttempt.objects.filter(mailing__owner=user)
        successful = attempts.filter(status=SendAttempt.Status.SUCCESS).count()
        failed = attempts.filter(status=SendAttempt.Status.FAILED).count()
        stats = {
            "total_mailings": mailings.count(),
            "total_attempts": attempts.count(),
            "successful_attempts": successful,
            "failed_attempts": failed,
            "sent_messages": successful,
        }
        cache.set(key, stats, settings.CACHE_TTL_STATS)
    return stats
