from django.contrib import admin

from .models import Mailing, Message, Recipient, SendAttempt


@admin.register(Recipient)
class RecipientAdmin(admin.ModelAdmin):
    list_display = ["full_name", "email", "owner", "created_at"]
    search_fields = ["full_name", "email"]
    list_filter = ["owner"]


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ["subject", "owner", "created_at"]
    search_fields = ["subject"]
    list_filter = ["owner"]


@admin.register(Mailing)
class MailingAdmin(admin.ModelAdmin):
    list_display = ["__str__", "status", "start_time", "end_time", "is_disabled", "owner"]
    list_filter = ["status", "is_disabled"]
    date_hierarchy = "start_time"


@admin.register(SendAttempt)
class SendAttemptAdmin(admin.ModelAdmin):
    list_display = ["mailing", "status", "attempt_time"]
    list_filter = ["status"]
    readonly_fields = ["attempt_time"]
