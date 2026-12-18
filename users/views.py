from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django.contrib.auth.views import (
    LoginView,
    LogoutView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views.decorators.http import require_POST

from .forms import EmailLoginForm, RegisterForm
from .models import User
from .services import send_activation_email, send_welcome_email


def register(request: HttpRequest, template_name: str = "users/register.html") -> HttpResponse:
    """Регистрация: создаёт неактивного пользователя и отправляет письмо-подтверждение."""
    if request.user.is_authenticated:
        return redirect("mailing:home")
    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            try:
                send_activation_email(request, user)
            except Exception:  # noqa: BLE001 - ошибка почты не должна ломать регистрацию
                messages.warning(
                    request,
                    "Аккаунт создан, но письмо с подтверждением отправить не удалось. "
                    "Обратитесь к администратору.",
                )
            else:
                messages.success(
                    request,
                    "Регистрация прошла успешно. Мы отправили письмо со ссылкой для подтверждения e-mail.",
                )
            return redirect("users:login")
    else:
        form = RegisterForm()
    return render(request, template_name, {"form": form})


def activate(request: HttpRequest, uidb64: str, token: str) -> HttpResponse:
    """Активирует аккаунт по ссылке из письма."""
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (User.DoesNotExist, ValueError, TypeError, OverflowError):
        user = None

    if user is not None and default_token_generator.check_token(user, token):
        if not user.is_active:
            user.is_active = True
            user.save(update_fields=["is_active"])
            send_welcome_email(user)
            messages.success(request, "E-mail подтверждён. Теперь вы можете войти в систему.")
        else:
            messages.info(request, "Аккаунт уже активирован. Войдите в систему.")
        return redirect("users:login")

    messages.error(request, "Ссылка подтверждения недействительна или устарела.")
    return redirect("users:login")


class EmailLoginView(LoginView):
    template_name = "users/login.html"
    authentication_form = EmailLoginForm

    def form_valid(self, form):
        messages.success(self.request, "Вы успешно вошли в систему.")
        return super().form_valid(form)


class EmailLogoutView(LogoutView):
    next_page = reverse_lazy("mailing:home")


class CustomPasswordResetView(PasswordResetView):
    template_name = "users/password_reset_form.html"
    email_template_name = "users/password_reset_email.html"
    subject_template_name = "users/password_reset_subject.txt"
    success_url = reverse_lazy("users:password_reset_done")


class CustomPasswordResetDoneView(PasswordResetDoneView):
    template_name = "users/password_reset_done.html"


class CustomPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = "users/password_reset_confirm.html"
    success_url = reverse_lazy("users:password_reset_complete")


class CustomPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = "users/password_reset_complete.html"


@login_required
@require_POST
def resend_activation(request: HttpRequest) -> HttpResponse:
    """Повторная отправка письма для неподтверждённого аккаунта."""
    if request.user.is_active:
        return redirect("mailing:home")
    send_activation_email(request, request.user)
    messages.info(request, "Письмо с подтверждением отправлено повторно.")
    return redirect("users:login")
