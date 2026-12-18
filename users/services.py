"""Сервис отправки писем: подтверждение e-mail, сброс пароля и рассылки."""

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode


def build_absolute_uri(request, path: str) -> str:
    """Собирает полный URL с учётом текущего хоста запроса."""
    return request.build_absolute_uri(path)


def send_activation_email(request, user) -> None:
    """Отправляет письмо со ссылкой подтверждения регистрации."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    path = reverse("users:activate", kwargs={"uidb64": uid, "token": token})
    link = build_absolute_uri(request, path)
    send_mail(
        subject="Подтвердите ваш e-mail",
        message=(
            "Здравствуйте!\n\n"
            "Вы зарегистрировались в сервисе управления рассылками.\n"
            f"Чтобы подтвердить e-mail и активировать аккаунт, перейдите по ссылке:\n{link}\n\n"
            "Если вы не регистрировались, просто проигнорируйте это письмо."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )


def send_welcome_email(user) -> None:
    """Приветственное письмо после подтверждения e-mail."""
    send_mail(
        subject="Добро пожаловать в сервис рассылок",
        message=(
            f"Здравствуйте, {user.display_name}!\n\n"
            "Ваш e-mail подтверждён. Теперь вы можете создавать рассылки, "
            "получателей и сообщения."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=True,
    )
