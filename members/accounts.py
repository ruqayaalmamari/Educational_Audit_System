"""
تفعيل حسابات الأعضاء واستعادة كلمة المرور بالبريد الإلكتروني.

- كلمة المرور الأولية الموحدة لجميع الأعضاء: DEFAULT_MEMBER_PASSWORD.
- عند الدخول الأول يُطلب من العضو تفعيل حسابه بتغيير كلمة المرور.
- عند نسيان كلمة المرور تُرسل رسالة إلى البريد المسجل لإعادة تعيينها.
"""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordResetForm
from django.contrib.auth.views import (
    PasswordChangeView,
    PasswordResetCompleteView,
    PasswordResetConfirmView,
    PasswordResetDoneView,
    PasswordResetView,
)
from django.urls import reverse_lazy
from django.utils import translation

from members.models import MemberAccess

def _load_default_password():
    """كلمة المرور الأولية تُقرأ من ملف محلي لا يُرفع إلى GitHub (default_password.txt)."""
    import os
    from pathlib import Path
    from django.conf import settings
    p = Path(settings.BASE_DIR) / "default_password.txt"
    try:
        v = p.read_text(encoding="utf-8").strip()
        if v:
            return v
    except OSError:
        pass
    return os.environ.get("DEFAULT_MEMBER_PASSWORD", "").strip() or "ChangeMe@2026"


DEFAULT_MEMBER_PASSWORD = _load_default_password()


class ArabicMessagesMixin:
    """رسائل التحقق من كلمة المرور بالعربية في هذه الصفحات فقط."""

    def dispatch(self, request, *args, **kwargs):
        with translation.override("ar"):
            response = super().dispatch(request, *args, **kwargs)
            if hasattr(response, "render") and not getattr(
                response, "is_rendered", True
            ):
                response.render()
            return response


def _activate(user):
    MemberAccess.objects.filter(user=user).update(
        must_change_password=False,
        credentials_delivered=True,
    )


class MemberPasswordChangeView(ArabicMessagesMixin, PasswordChangeView):
    """تغيير كلمة المرور، وهو نفسه تفعيل الحساب عند الدخول الأول."""

    template_name = "registration/change_password.html"
    success_url = reverse_lazy("password_changed")

    def _activation(self):
        access = MemberAccess.objects.filter(user=self.request.user).first()
        return bool(access and access.must_change_password)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["activation"] = self._activation()
        return context

    def form_valid(self, form):
        activation = self._activation()
        response = super().form_valid(form)
        _activate(self.request.user)
        self.request.session["account_activated"] = activation
        return response


class MemberPasswordResetForm(PasswordResetForm):
    """يقبل رقم الملف الوظيفي أو البريد الإلكتروني."""

    email = forms.CharField(
        label="رقم الملف الوظيفي أو البريد الإلكتروني",
        max_length=254,
    )

    def get_users(self, identifier):
        identifier = (identifier or "").strip()
        User = get_user_model()
        users = User.objects.filter(is_active=True).filter(
            username=identifier
        ) | User.objects.filter(is_active=True, email__iexact=identifier)
        for user in users.distinct():
            if user.email and user.has_usable_password():
                yield user


class MemberPasswordResetView(ArabicMessagesMixin, PasswordResetView):
    template_name = "registration/password_reset_form.html"
    email_template_name = "registration/password_reset_email.txt"
    html_email_template_name = "registration/password_reset_email.html"
    subject_template_name = "registration/password_reset_subject.txt"
    form_class = MemberPasswordResetForm
    success_url = reverse_lazy("password_reset_done")


class MemberPasswordResetDoneView(ArabicMessagesMixin, PasswordResetDoneView):
    template_name = "registration/password_reset_done.html"


class MemberPasswordResetConfirmView(ArabicMessagesMixin, PasswordResetConfirmView):
    template_name = "registration/password_reset_confirm.html"
    success_url = reverse_lazy("password_reset_complete")

    def form_valid(self, form):
        response = super().form_valid(form)
        _activate(form.user)
        return response


class MemberPasswordResetCompleteView(ArabicMessagesMixin, PasswordResetCompleteView):
    template_name = "registration/password_reset_complete.html"
