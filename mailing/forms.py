from django import forms
from django.utils import timezone

from .models import Mailing, Message, Recipient

DATETIME_FORMAT = "%Y-%m-%dT%H:%M:%S"
DATETIME_INPUT_FORMATS = [
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
]


class BootstrapFormMixin:
    """Проставляет Bootstrap-классы всем полям формы."""

    def _apply_bootstrap(self):
        for field in self.fields.values():
            widget = field.widget
            css_class = widget.attrs.get("class", "")
            if isinstance(widget, (forms.CheckboxInput, forms.CheckboxSelectMultiple, forms.RadioSelect)):
                continue
            if isinstance(widget, forms.SelectMultiple):
                widget.attrs["class"] = f"{css_class} form-select".strip()
            elif isinstance(widget, forms.Select):
                widget.attrs["class"] = f"{css_class} form-select".strip()
            else:
                widget.attrs["class"] = f"{css_class} form-control".strip()


class RecipientForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Recipient
        fields = ["email", "full_name", "comment"]
        widgets = {
            "comment": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class MessageForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Message
        fields = ["subject", "body"]
        widgets = {
            "body": forms.Textarea(attrs={"rows": 6}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._apply_bootstrap()


class MailingForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Mailing
        fields = ["start_time", "end_time", "message", "recipients"]
        widgets = {
            "start_time": forms.DateTimeInput(
                format=DATETIME_FORMAT,
                attrs={"type": "datetime-local", "step": "1"},
            ),
            "end_time": forms.DateTimeInput(
                format=DATETIME_FORMAT,
                attrs={"type": "datetime-local", "step": "1"},
            ),
            "recipients": forms.SelectMultiple(attrs={"size": 6}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["start_time"].input_formats = DATETIME_INPUT_FORMATS
        self.fields["end_time"].input_formats = DATETIME_INPUT_FORMATS
        if user is not None and not user.is_manager:
            self.fields["message"].queryset = Message.objects.filter(owner=user)
            self.fields["recipients"].queryset = Recipient.objects.filter(owner=user)
        self._apply_bootstrap()

    def clean_start_time(self):
        start_time = self.cleaned_data["start_time"]
        if self.instance.pk:
            original = (
                Mailing.objects.filter(pk=self.instance.pk)
                .values_list("start_time", flat=True)
                .first()
            )
            if original and start_time.replace(microsecond=0) == original.replace(microsecond=0):
                return original
        if start_time < timezone.now():
            raise forms.ValidationError("Дата и время начала не может быть в прошлом.")
        return start_time

    def clean(self):
        cleaned_data = super().clean()
        start_time = cleaned_data.get("start_time")
        end_time = cleaned_data.get("end_time")
        if start_time and end_time and start_time >= end_time:
            self.add_error(
                "end_time",
                "Дата и время окончания должна быть позже даты и времени начала.",
            )
        return cleaned_data
