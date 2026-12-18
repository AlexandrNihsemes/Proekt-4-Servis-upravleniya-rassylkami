from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class Recipient(models.Model):
    """Получатель рассылки."""

    email = models.EmailField("Email", unique=True)
    full_name = models.CharField("Ф. И. О.", max_length=255)
    comment = models.TextField("Комментарий", blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Владелец",
        on_delete=models.CASCADE,
        related_name="recipients",
    )
    created_at = models.DateTimeField("Дата создания", auto_now_add=True)

    class Meta:
        verbose_name = "Получатель рассылки"
        verbose_name_plural = "Получатели рассылки"
        ordering = ["full_name", "email"]

    def __str__(self):
        return f"{self.full_name} ({self.email})"


class Message(models.Model):
    """Шаблон письма для рассылки."""

    subject = models.CharField("Тема письма", max_length=255)
    body = models.TextField("Тело письма")
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Владелец",
        on_delete=models.CASCADE,
        related_name="messages",
    )
    created_at = models.DateTimeField("Дата создания", auto_now_add=True)

    class Meta:
        verbose_name = "Сообщение"
        verbose_name_plural = "Сообщения"
        ordering = ["-created_at"]

    def __str__(self):
        return self.subject


class Mailing(models.Model):
    """Рассылка: сообщение, список получателей и период отправки."""

    class Status(models.TextChoices):
        CREATED = "Создана", "Создана"
        RUNNING = "Запущена", "Запущена"
        FINISHED = "Завершена", "Завершена"

    start_time = models.DateTimeField("Дата и время начала отправки")
    end_time = models.DateTimeField("Дата и время окончания отправки")
    status = models.CharField(
        "Статус",
        max_length=20,
        choices=Status.choices,
        default=Status.CREATED,
    )
    message = models.ForeignKey(
        Message,
        verbose_name="Сообщение",
        on_delete=models.PROTECT,
        related_name="mailings",
    )
    recipients = models.ManyToManyField(
        Recipient,
        verbose_name="Получатели",
        related_name="mailings",
        blank=True,
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Владелец",
        on_delete=models.CASCADE,
        related_name="mailings",
    )
    is_disabled = models.BooleanField("Отключена менеджером", default=False)
    created_at = models.DateTimeField("Дата создания", auto_now_add=True)

    class Meta:
        verbose_name = "Рассылка"
        verbose_name_plural = "Рассылки"
        ordering = ["-start_time"]

    def __str__(self):
        return f"Рассылка «{self.message.subject}» ({self.start_time:%d.%m.%Y %H:%M})"

    def calculate_status(self, now=None) -> str:
        """Вычисляет статус по текущему времени."""
        now = now or timezone.now()
        if now < self.start_time:
            return self.Status.CREATED
        if now <= self.end_time:
            return self.Status.RUNNING
        return self.Status.FINISHED

    def update_status(self) -> str:
        """Пересчитывает статус и сохраняет его в БД, если он изменился."""
        new_status = self.calculate_status()
        if self.status != new_status:
            self.status = new_status
            models.Model.save(self, update_fields=["status"])
        return self.status

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if not self.pk or update_fields is None:
            self.status = self.calculate_status()
        super().save(*args, **kwargs)

    def clean(self):
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            raise ValidationError(
                {"end_time": "Дата и время окончания должна быть позже даты и времени начала."}
            )
        if self.start_time and self._state.adding and self.start_time < timezone.now():
            raise ValidationError(
                {"start_time": "Дата и время начала не может быть в прошлом."}
            )

    @property
    def can_be_sent(self) -> bool:
        """Разрешена ли отправка прямо сейчас."""
        now = timezone.now()
        return (
            not self.is_disabled
            and self.start_time <= now <= self.end_time
        )

    @classmethod
    def refresh_statuses(cls) -> None:
        """Обновляет статусы всех рассылок по текущему времени."""
        for mailing in cls.objects.only("pk", "status", "start_time", "end_time"):
            mailing.update_status()


class SendAttempt(models.Model):
    """Попытка отправки письма одному получателю."""

    class Status(models.TextChoices):
        SUCCESS = "Успешно", "Успешно"
        FAILED = "Не успешно", "Не успешно"

    attempt_time = models.DateTimeField("Дата и время попытки", auto_now_add=True)
    status = models.CharField("Статус", max_length=20, choices=Status.choices)
    server_response = models.TextField("Ответ почтового сервера", blank=True)
    mailing = models.ForeignKey(
        Mailing,
        verbose_name="Рассылка",
        on_delete=models.CASCADE,
        related_name="attempts",
    )

    class Meta:
        verbose_name = "Попытка рассылки"
        verbose_name_plural = "Попытки рассылок"
        ordering = ["-attempt_time"]

    def __str__(self):
        return f"{self.mailing_id}: {self.status} ({self.attempt_time:%d.%m.%Y %H:%M})"
