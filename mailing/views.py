from typing import Any

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.db.models import QuerySet
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, ListView, TemplateView, UpdateView

from users.models import User

from . import services
from .forms import MailingForm, MessageForm, RecipientForm
from .models import Mailing, Message, Recipient, SendAttempt


class ManagerRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Доступ только менеджеру или суперпользователю."""

    def test_func(self) -> bool:
        return self.request.user.is_authenticated and self.request.user.is_manager

    def handle_no_permission(self) -> HttpResponse:
        if self.request.user.is_authenticated:
            raise PermissionDenied("Действие доступно только менеджеру.")
        return super().handle_no_permission()


class OwnerQuerysetMixin(LoginRequiredMixin):
    """Пользователь видит только свои объекты, менеджер — все."""

    def get_queryset(self) -> QuerySet:
        queryset = super().get_queryset()
        user = self.request.user
        if user.is_manager:
            return queryset
        return queryset.filter(owner=user)


class OwnerOnlyQuerysetMixin(LoginRequiredMixin):
    """Изменять и удалять объект может только его владелец (менеджер — тоже нет)."""

    def get_queryset(self) -> QuerySet:
        return super().get_queryset().filter(owner=self.request.user)


class OwnerSetMixin:
    """Автоматически назначает текущего пользователя владельцем нового объекта."""

    def form_valid(self, form):
        if getattr(self, "object", None) is None:
            form.instance.owner = self.request.user
        return super().form_valid(form)


class HomeView(TemplateView):
    template_name = "mailing/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["stats"] = services.get_home_stats()
        return context


# --- Получатели ---

class RecipientListView(OwnerQuerysetMixin, ListView):
    model = Recipient
    template_name = "mailing/recipient_list.html"
    context_object_name = "recipients"
    paginate_by = 20


class RecipientDetailView(OwnerQuerysetMixin, DetailView):
    model = Recipient
    template_name = "mailing/recipient_detail.html"
    context_object_name = "recipient"


class RecipientCreateView(OwnerSetMixin, LoginRequiredMixin, CreateView):
    model = Recipient
    form_class = RecipientForm
    template_name = "mailing/recipient_form.html"
    success_url = reverse_lazy("mailing:recipient_list")

    def form_valid(self, form):
        messages.success(self.request, "Получатель добавлен.")
        return super().form_valid(form)


class RecipientUpdateView(OwnerOnlyQuerysetMixin, UpdateView):
    model = Recipient
    form_class = RecipientForm
    template_name = "mailing/recipient_form.html"
    success_url = reverse_lazy("mailing:recipient_list")

    def form_valid(self, form):
        messages.success(self.request, "Получатель обновлён.")
        return super().form_valid(form)


class RecipientDeleteView(OwnerOnlyQuerysetMixin, DeleteView):
    model = Recipient
    template_name = "mailing/recipient_confirm_delete.html"
    context_object_name = "recipient"
    success_url = reverse_lazy("mailing:recipient_list")

    def form_valid(self, form):
        messages.success(self.request, "Получатель удалён.")
        return super().form_valid(form)


# --- Сообщения ---

class MessageListView(OwnerQuerysetMixin, ListView):
    model = Message
    template_name = "mailing/message_list.html"
    context_object_name = "messages_list"
    paginate_by = 20


class MessageDetailView(OwnerQuerysetMixin, DetailView):
    model = Message
    template_name = "mailing/message_detail.html"
    context_object_name = "message"


class MessageCreateView(OwnerSetMixin, LoginRequiredMixin, CreateView):
    model = Message
    form_class = MessageForm
    template_name = "mailing/message_form.html"
    success_url = reverse_lazy("mailing:message_list")

    def form_valid(self, form):
        messages.success(self.request, "Сообщение создано.")
        return super().form_valid(form)


class MessageUpdateView(OwnerOnlyQuerysetMixin, UpdateView):
    model = Message
    form_class = MessageForm
    template_name = "mailing/message_form.html"
    success_url = reverse_lazy("mailing:message_list")

    def form_valid(self, form):
        messages.success(self.request, "Сообщение обновлено.")
        return super().form_valid(form)


class MessageDeleteView(OwnerOnlyQuerysetMixin, DeleteView):
    model = Message
    template_name = "mailing/message_confirm_delete.html"
    context_object_name = "message"
    success_url = reverse_lazy("mailing:message_list")

    def form_valid(self, form):
        messages.success(self.request, "Сообщение удалено.")
        return super().form_valid(form)


# --- Рассылки ---

class MailingListView(OwnerQuerysetMixin, ListView):
    model = Mailing
    template_name = "mailing/mailing_list.html"
    context_object_name = "mailings"
    paginate_by = 20

    def get_queryset(self) -> QuerySet:
        Mailing.refresh_statuses()
        return super().get_queryset().select_related("message", "owner").prefetch_related("recipients")


class MailingDetailView(OwnerQuerysetMixin, DetailView):
    model = Mailing
    template_name = "mailing/mailing_detail.html"
    context_object_name = "mailing"

    def get_object(self, queryset=None):
        obj = super().get_object(queryset)
        obj.update_status()
        return obj

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["attempts"] = self.object.attempts.select_related("mailing")[:50]
        return context


class MailingCreateView(OwnerSetMixin, LoginRequiredMixin, CreateView):
    model = Mailing
    form_class = MailingForm
    template_name = "mailing/mailing_form.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        messages.success(self.request, "Рассылка создана.")
        services.invalidate_home_stats()
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("mailing:mailing_detail", kwargs={"pk": self.object.pk})


class MailingUpdateView(OwnerOnlyQuerysetMixin, UpdateView):
    model = Mailing
    form_class = MailingForm
    template_name = "mailing/mailing_form.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.request.user
        return kwargs

    def form_valid(self, form):
        messages.success(self.request, "Рассылка обновлена.")
        services.invalidate_home_stats()
        return super().form_valid(form)

    def get_success_url(self):
        return reverse_lazy("mailing:mailing_detail", kwargs={"pk": self.object.pk})


class MailingDeleteView(OwnerOnlyQuerysetMixin, DeleteView):
    model = Mailing
    template_name = "mailing/mailing_confirm_delete.html"
    context_object_name = "mailing"
    success_url = reverse_lazy("mailing:mailing_list")

    def form_valid(self, form):
        messages.success(self.request, "Рассылка удалена.")
        services.invalidate_home_stats()
        return super().form_valid(form)


class MailingSendView(LoginRequiredMixin, View):
    """Запуск рассылки по требованию; доступен только владельцу рассылки."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        mailing = get_object_or_404(Mailing, pk=pk, owner=request.user)

        result = services.send_mailing(mailing)
        if not result.ok:
            messages.error(request, result.error)
        else:
            messages.success(
                request,
                f"Рассылка отправлена: успешно — {result.sent}, с ошибкой — {result.failed}.",
            )
        return redirect("mailing:mailing_detail", pk=mailing.pk)


class MailingDisableView(ManagerRequiredMixin, View):
    """Менеджер отключает/включает рассылку."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        mailing = get_object_or_404(Mailing, pk=pk)
        mailing.is_disabled = not mailing.is_disabled
        mailing.save(update_fields=["is_disabled"])
        services.invalidate_home_stats()
        state = "отключена" if mailing.is_disabled else "включена"
        messages.success(request, f"Рассылка {state}.")
        return redirect("mailing:mailing_detail", pk=mailing.pk)


# --- Статистика ---

class StatisticsView(LoginRequiredMixin, TemplateView):
    template_name = "mailing/statistics.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["stats"] = services.get_user_stats(self.request.user)
        context["attempts"] = SendAttempt.objects.filter(
            mailing__owner=self.request.user
        ).select_related("mailing", "mailing__message")[:50]
        return context


# --- Менеджер: пользователи ---

class UserListView(ManagerRequiredMixin, ListView):
    model = User
    template_name = "mailing/user_list.html"
    context_object_name = "users"
    paginate_by = 20


class UserToggleActiveView(ManagerRequiredMixin, View):
    """Блокировка/разблокировка пользователя менеджером."""

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        user = get_object_or_404(User, pk=pk)
        if user.pk == request.user.pk:
            messages.error(request, "Нельзя заблокировать самого себя.")
            return redirect("mailing:user_list")
        user.is_active = not user.is_active
        user.save(update_fields=["is_active"])
        state = "разблокирован" if user.is_active else "заблокирован"
        messages.success(request, f"Пользователь {user.email} {state}.")
        return redirect("mailing:user_list")
