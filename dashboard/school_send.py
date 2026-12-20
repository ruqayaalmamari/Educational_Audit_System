"""إرسال نسخة من الاستمارة المعتمدة إلى المدرسة: بالبريد الإلكتروني (PDF مرفق) أو عبر واتساب لممثل المدرسة."""

import json
import re
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import validate_email
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST


def email_configured():
    """هل البريد الصادر مفعّل (ملف email_settings.json)؟"""
    backend = (getattr(settings, "MAILERS", {}).get("default") or {}).get("BACKEND", "")
    if not backend:
        backend = getattr(settings, "EMAIL_BACKEND", "")
    return "console" not in backend and "dummy" not in backend


def wa_number(phone):
    """رقم بصيغة واتساب الدولية (عُمان 968)."""
    digits = re.sub(r"\D", "", str(phone or ""))
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 8:
        digits = "968" + digits
    return digits if len(digits) >= 10 else ""


def school_message(audit):
    from dashboard.years import ar_year

    teacher = audit.teacher_name or ""
    return (
        "السلام عليكم ورحمة الله وبركاته،\n"
        f"تحية طيبة، نرفق لكم نسخة من استمارة الفحص والتدقيق النهائي المعتمدة لمادة «{audit.get_subject_display()}» "
        f"للمعلم/ة {teacher} – {audit.school.name if audit.school_id else ''}"
        f"، العام الدراسي {ar_year(audit.academic_year)}.\n"
        "مع خالص الشكر والتقدير،\nفريق الفحص والتدقيق – المديرية العامة للتقويم التربوي"
    )


def can_send(user, audit):
    from members.access import can_follow_team

    from .signatures import is_team_leader

    if user.is_superuser or audit.examiner_id == user.id:
        return True
    return is_team_leader(user, audit.team) or can_follow_team(user, audit.team)


def contacts_for(forms):
    """بريد المدرسة وأرقام ممثليها لكل استمارة (لنافذة الإرسال)."""
    from schools.models import SchoolRepresentative

    ids = {f.school_id for f in forms if f.school_id}
    reps = {}
    for r in SchoolRepresentative.objects.filter(school_id__in=ids).order_by("school_id", "order", "id"):
        num = wa_number(r.phone)
        if num:
            reps.setdefault(r.school_id, []).append({"name": r.name, "phone": r.phone, "wa": num})
    sender_ids = {f.school_sent_by_id for f in forms if f.school_sent_at and f.school_sent_by_id}
    senders = {}
    if sender_ids:
        from members.models import MemberAccess

        senders = dict(
            MemberAccess.objects.filter(user_id__in=sender_ids).values_list("user_id", "member__name")
        )
    for f in forms:
        f.school_sent_note = sent_note(f, senders)
        f.school_changed_after_sent = bool(
            f.school_sent_at and (
                (f.updated_at and f.updated_at > f.school_sent_at)
                or (f.approved_at and f.approved_at > f.school_sent_at)
            )
        )
        f.school_email = f.school.email if f.school_id else ""
        f.school_reps = reps.get(f.school_id, [])
        f.school_msg = quote(school_message(f)) if f.approved_at else ""
        f.school_reps_json = json.dumps(f.school_reps, ensure_ascii=False)


def sent_note(audit, senders=None):
    """وصف آخر إرسال للمدرسة: متى وكيف وإلى من ومن أرسلها."""
    if not audit.school_sent_at:
        return ""
    when = timezone.localtime(audit.school_sent_at).strftime("%Y/%m/%d %H:%M")
    via = "بالبريد الإلكتروني" if audit.school_sent_via == "email" else "عبر واتساب"
    to = audit.school_sent_to or ""
    if audit.school_sent_via == "email" and to:
        to = "إلى " + to
    elif to.startswith("واتساب "):
        to = "إلى " + to[len("واتساب "):]
    who = ""
    if audit.school_sent_by_id:
        name = (senders or {}).get(audit.school_sent_by_id)
        if name is None and getattr(audit, "school_sent_by", None):
            name = audit.school_sent_by.get_full_name() or audit.school_sent_by.get_username()
        who = f" – بواسطة {name}" if name else ""
    return f"{when} {via} {to}{who}".replace("  ", " ").strip()


def _mark(audit, user, via, to):
    from forms_library.models import PhysicsAudit

    now = timezone.now()
    PhysicsAudit.objects.filter(pk=audit.pk).update(
        school_sent_at=now, school_sent_via=via, school_sent_to=to[:200], school_sent_by=user
    )
    try:
        from .audit import log_action

        log_action(
            "update",
            target_type="إرسال استمارة للمدرسة",
            target_id=audit.pk,
            description=f"إرسال نسخة معتمدة ({'بريد' if via == 'email' else 'واتساب'}) إلى {to}: {audit}",
            team=audit.team,
        )
    except Exception:
        pass


@login_required(login_url="/login/")
@require_POST
def send_to_school(request, team_id, audit_id):
    from forms_library.models import PhysicsAudit

    audit = get_object_or_404(PhysicsAudit.objects.select_related("school"), pk=audit_id, team=team_id)
    if not can_send(request.user, audit):
        raise PermissionDenied("الإرسال لرئيس الفريق والمقرر وفاحص الاستمارة")
    back = request.POST.get("next") or "/"
    if not back.startswith("/"):
        back = "/"
    via = request.POST.get("via", "email")

    if not audit.approved_at:
        if via == "whatsapp":
            return JsonResponse({"ok": False, "error": "الاستمارة غير معتمدة"}, status=400)
        messages.error(request, "لا تُرسل الاستمارة للمدرسة قبل اعتمادها.")
        return redirect(back)

    # واتساب: يُفتح من المتصفح، وهنا يُسجَّل الإرسال فقط
    if via == "whatsapp":
        to = request.POST.get("to", "")[:200]
        _mark(audit, request.user, "whatsapp", "واتساب " + to)
        return JsonResponse({"ok": True})

    # البريد الإلكتروني
    email = (request.POST.get("email") or "").strip()
    try:
        validate_email(email)
    except ValidationError:
        messages.error(request, "اكتب بريدًا إلكترونيًا صحيحًا للمدرسة.")
        return redirect(back)
    if audit.school_id and request.POST.get("save_email") and audit.school.email != email:
        audit.school.email = email
        audit.school.save(update_fields=["email"])
    if audit.school_sent_at and not request.POST.get("resend"):
        messages.warning(
            request,
            "سبق إرسال هذه الاستمارة للمدرسة (" + sent_note(audit) + "). "
            "لم تُرسل مرة أخرى؛ افتح نافذة الإرسال واختر «إرسال مرة أخرى» إن كنت تريد ذلك.",
        )
        return redirect(back)
    if not email_configured():
        messages.error(
            request,
            "البريد الصادر غير مفعّل في النظام بعد. انسخ الملف email_settings.example.json باسم "
            "email_settings.json في مجلد النظام واكتب فيه بيانات بريد الإرسال، ثم أعد تشغيل الخادم. "
            "حُفظ بريد المدرسة، ويمكنك الآن الإرسال عبر واتساب.",
        )
        return redirect(back)

    from django.core.mail import EmailMessage
    from forms_library.views import build_audit_pdf

    try:
        pdf = build_audit_pdf(audit)
    except Exception as e:  # noqa: BLE001
        messages.error(request, f"تعذر إنشاء ملف PDF للاستمارة: {e}")
        return redirect(back)

    subject = f"استمارة الفحص والتدقيق النهائي – {audit.get_subject_display()} – {audit.teacher_name}"
    msg = EmailMessage(subject, school_message(audit), None, [email])
    if request.user.email:
        msg.reply_to = [request.user.email]
    safe = re.sub(r'[\\/:*?"<>|]+', " ", f"{audit.get_subject_display()} - {audit.teacher_name}").strip()
    msg.attach(f"{safe}.pdf", pdf, "application/pdf")
    try:
        msg.send(fail_silently=False)
    except Exception as e:  # noqa: BLE001
        messages.error(request, f"تعذر إرسال البريد: {e}")
        return redirect(back)

    _mark(audit, request.user, "email", email)
    messages.success(request, f"✔ أُرسلت نسخة الاستمارة المعتمدة إلى بريد المدرسة {email}.")
    return redirect(back)
