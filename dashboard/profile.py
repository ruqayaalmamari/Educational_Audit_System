"""ملفي الشخصي: بيانات العضو، تغيير كلمة المرور، التوقيع، إحصائيات ونشاط."""

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.utils import translation

from members.models import MemberAccess


AR_ERRORS = {
    "password_incorrect": "كلمة المرور الحالية غير صحيحة.",
    "password_mismatch": "كلمتا المرور الجديدتان غير متطابقتين.",
    "password_too_short": "كلمة المرور الجديدة قصيرة جدًا (8 أحرف على الأقل).",
    "password_too_common": "كلمة المرور الجديدة شائعة جدًا.",
    "password_entirely_numeric": "كلمة المرور الجديدة لا يجوز أن تكون أرقامًا فقط.",
    "password_too_similar": "كلمة المرور الجديدة مشابهة جدًا لبياناتك.",
    "required": "أكمل جميع حقول كلمة المرور.",
}


def _avatar(user):
    """نفس الصورة الرمزية في «مختصر إنجازك» بالرئيسية."""
    try:
        from .my_summary import ANIMALS
        return ANIMALS[(user.id * 7) % len(ANIMALS)]
    except Exception:
        return ""


def _stats(user, member):
    from forms_library.models import PhysicsAudit

    qs = PhysicsAudit.objects.filter(examiner=user)
    return {
        "saved": qs.count(),
        "approved": qs.filter(approved_at__isnull=False).count(),
        "returned": qs.filter(returned_at__isnull=False).count(),
        "teacher_signed": qs.filter(teacher_signed_at__isnull=False).count()
        if hasattr(PhysicsAudit, "teacher_signed_at") else None,
    }


@login_required(login_url="/login/")
def my_profile(request):
    from .audit import log_action
    from .models import ActivityLog, MemberSignature
    from .views import TEAMS

    user = request.user
    access = MemberAccess.objects.select_related("member").filter(user=user).first()
    member = access.member if access else None
    pw_form = None

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "contact":
            email = request.POST.get("email", "").strip()
            phone = request.POST.get("phone", "").strip()[:30]
            if email:
                try:
                    validate_email(email)
                except ValidationError:
                    messages.error(request, "صيغة البريد الإلكتروني غير صحيحة.")
                    return redirect("my_profile")
            changes = []
            if email != (user.email or ""):
                user.email = email
                user.save(update_fields=["email"])
                changes.append("البريد")
            if member and phone != (member.phone or ""):
                member.phone = phone
                member.save(update_fields=["phone"])
                changes.append("الهاتف")
            if changes:
                log_action("update", target_type="ملفي الشخصي", target_id=user.pk,
                           description="تحديث " + " و".join(changes),
                           team=member.team if member else None)
                messages.success(request, "تم حفظ بيانات التواصل.")
            else:
                messages.info(request, "لا توجد تغييرات.")
            return redirect("my_profile")

        if action == "password":
            with translation.override("ar"):
                pw_form = PasswordChangeForm(user, request.POST)
                ok = pw_form.is_valid()
                if ok:
                    pw_form.save()
                    update_session_auth_hash(request, pw_form.user)
                    MemberAccess.objects.filter(user=user).update(
                        must_change_password=False, credentials_delivered=True
                    )
                    log_action("update", target_type="ملفي الشخصي", target_id=user.pk,
                               description="تغيير كلمة المرور", team=member.team if member else None)
                    messages.success(request, "تم تغيير كلمة المرور بنجاح.")
                    return redirect("my_profile")
                errors = []
                for errs in pw_form.errors.as_data().values():
                    for e in errs:
                        msg = AR_ERRORS.get(e.code)
                        errors.append(msg or " ".join(e.messages))
            for e in errors:
                messages.error(request, e)
            return redirect("/me/#security")

    # بيانات العرض
    team_name = ""
    if member and member.team and member.role != "supervisor":
        team_name = next((t["name"] for t in TEAMS if t["id"] == member.team), "")
    if user.is_superuser:
        role = "مدير النظام"
    elif member:
        role = member.get_role_display()
    else:
        role = "مستخدم"
    name = member.name if member else (user.get_full_name() or user.username)

    try:
        from members.accounts import DEFAULT_MEMBER_PASSWORD
        default_pw = user.check_password(DEFAULT_MEMBER_PASSWORD)
    except Exception:
        default_pw = False

    logins = list(
        ActivityLog.objects.filter(user=user, action="login").values_list("created_at", flat=True)[:2]
    )
    prev_login = logins[1] if len(logins) > 1 else None

    activity = list(
        ActivityLog.objects.filter(user=user).exclude(action__in=["login", "logout", "login_failed"])[:5]
    )

    has_sig = MemberSignature.objects.filter(user=user).exists()
    my_team = member.team if (member and member.team and member.role != "supervisor") else None

    return render(request, "dashboard/my_profile.html", {
        "page_title": "ملفي الشخصي",
        "team": {"name": "البيانات والإعدادات الشخصية", "scope": "خاصة بك وحدك"},
        "nav_active": "me",
        "p_name": name,
        "p_initial": (name.strip()[:1] if name else "؟"),
        "p_avatar": _avatar(user),
        "p_role": role,
        "p_team": team_name,
        "p_member": member,
        "p_username": user.username,
        "p_email": user.email or "",
        "p_prev_login": prev_login,
        "p_joined": user.date_joined,
        "default_pw": default_pw,
        "has_sig": has_sig,
        "my_team": my_team,
        "activity": activity,
        "pw_form": pw_form,
    })
