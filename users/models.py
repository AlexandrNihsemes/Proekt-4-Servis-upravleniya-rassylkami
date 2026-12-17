from django.contrib.auth.models import AbstractUser
from django.db import models

from .managers import UserManager


class User(AbstractUser):
    """Пользователь сервиса рассылок. Вход выполняется по e-mail."""

    class Role(models.TextChoices):
        USER = "user", "Пользователь"
        MANAGER = "manager", "Менеджер"

    username = None
    email = models.EmailField("E-mail", unique=True)
    role = models.CharField(
        "Роль",
        max_length=20,
        choices=Role.choices,
        default=Role.USER,
    )

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta:
        verbose_name = "Пользователь"
        verbose_name_plural = "Пользователи"
        ordering = ["email"]

    def __str__(self):
        return self.email

    @property
    def is_manager(self) -> bool:
        """Менеджер или суперпользователь — доступ ко всем данным сервиса."""
        return self.role == self.Role.MANAGER or self.is_superuser

    @property
    def display_name(self) -> str:
        return self.first_name or self.email
