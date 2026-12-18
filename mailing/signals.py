"""Сброс кеша статистики при изменении данных."""

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import Mailing, Recipient, SendAttempt
from .services import invalidate_home_stats, invalidate_user_stats


@receiver([post_save, post_delete], sender=Recipient)
def clear_home_stats_on_recipient_change(sender, instance, **kwargs) -> None:
    invalidate_home_stats()


@receiver([post_save, post_delete], sender=Mailing)
def clear_stats_on_mailing_change(sender, instance, **kwargs) -> None:
    invalidate_home_stats()
    invalidate_user_stats(instance.owner_id)


@receiver([post_save, post_delete], sender=SendAttempt)
def clear_stats_on_attempt_change(sender, instance, **kwargs) -> None:
    try:
        owner_id = instance.mailing.owner_id
    except Mailing.DoesNotExist:
        owner_id = None
    if owner_id is not None:
        invalidate_user_stats(owner_id)
