"""
إرجاع الاستمارات للفاحص وإعادة إرسالها بعد التعديل.

الحالات: بانتظار الاعتماد ← (إرجاع بملاحظة) ← مُرجعة ← (تعديل وإعادة إرسال) ← بانتظار الاعتماد ← معتمدة
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST


def _user_name(user):
    if user is None:
        return ""
    if user.is_superuser:
        return "مدير النظام"
    from members.models import MemberAccess

    access = MemberAccess.objects.select_related("member").filter(user=user).first()
    return access.member.name if access else user.get_username()


def add_review(audit, action, user, note=""):
    from forms_library.models import AuditReview

    try:
        AuditReview.objects.create(
            audit=audit, action=action, note=note or "",
            user=user, user_name=_user_name(user),
        )
    except Exception:
        pass


def _notify(sender, recipient, subject, body):
    """رسالة في البريد الداخلي (لا توقف العملية إن فشلت)."""
    if recipient is None or sender is None or recipient.pk == sender.pk:
        return
    try:
        from .models import Message

        Message.objects.create(sender=sender, recipient=recipient, subject=subject[:200], body=body)
    except Exception:
        pass


def returned_count(user, team_id=None):
    from forms_library.models import PhysicsAudit

    if not user.is_authenticated:
        return 0
    qs = PhysicsAudit.objects.filter(returned_at__isnull=False)
    if team_id:
        qs = qs.filter(team=team_id)
    # رئيس الفريق والمقرر (والمشرف العام ومدير النظام) يطّلعون على مُرجعات الفريق كله
    from members.access import can_follow_team

    if not (user.is_superuser or (team_id and can_follow_team(user, team_id))):
        qs = qs.filter(examiner=user)
    return qs.count()


# ------------------------------------------------------------------
# رئيس الفريق: إرجاع الاستمارة
# ------------------------------------------------------------------
@login_required(login_url="/login/")
@require_POST
def return_audit(request, team_id):
    from forms_library.models import PhysicsAudit

    from .audit import log_action
    from .signatures import is_team_leader

    if not is_team_leader(request.user, team_id):
        raise PermissionDenied("الإرجاع متاح لرئيس الفريق فقط")

    ajax = request.headers.get("X-Requested-With") == "fetch"
    audit = get_object_or_404(PhysicsAudit, pk=request.POST.get("audit_id"), team=team_id)
    note = request.POST.get("note", "").strip()

    if not note:
        if ajax:
            return JsonResponse({"ok": False, "error": "اكتب الملاحظة التي ترسلها للفاحص."}, status=400)
        messages.error(request, "اكتب الملاحظة التي ترسلها للفاحص.")
    else:
        now = timezone.now()
        PhysicsAudit.objects.filter(pk=audit.pk).update(
            returned_at=now, returned_by=request.user, return_note=note,
            resubmitted_at=None, approved_at=None, approved_by=None,
        )
        add_review(audit, "returned", request.user, note)
        log_action("update", target_type="إرجاع استمارة", target_id=audit.pk,
                   description=f"أُرجعت للفاحص: {audit} — {note[:200]}", team=team_id)
        link = request.build_absolute_uri(reverse("returned_forms", args=[team_id]))
        _notify(
            request.user, audit.examiner,
            f"↩ أُرجعت استمارة للتعديل: {audit.get_subject_display()} – {audit.teacher_name}",
            f"أرجع رئيس الفريق الاستمارة التالية لإجراء التعديل:\n"
            f"المادة: {audit.get_subject_display()}\nالمعلم: {audit.teacher_name}\n"
            f"المدرسة: {audit.school.name if audit.school_id else ''}\n\n"
            f"ملاحظة رئيس الفريق:\n{note}\n\n"
            f"عدّل الاستمارة ثم اضغط «حفظ وإعادة الإرسال». الاستمارات المرجعة: {link}",
        )
        if ajax:
            return JsonResponse({"ok": True})
        messages.success(request, "أُرجعت الاستمارة للفاحص مع ملاحظتك.")

    next_url = request.POST.get("next", "")
    if not next_url.startswith("/") or next_url.startswith("//"):
        next_url = reverse("approvals", args=[team_id])
    return redirect(next_url)


# ------------------------------------------------------------------
# الفاحص: الاستمارات المرجعة
# ------------------------------------------------------------------
@login_required(login_url="/login/")
def returned_forms(request, team_id):
    from forms_library.models import PhysicsAudit
    from members.access import can_access_team
    from members.models import MemberAccess

    from .views import TEAMS

    team = next((t for t in TEAMS if t["id"] == team_id), None)
    if team is None:
        raise Http404()
    if not request.user.is_superuser:
        access = MemberAccess.objects.select_related("member").filter(user=request.user).first()
        if not can_access_team(access, team_id):
            raise PermissionDenied("لا يمكنك فتح استمارات فريق آخر")

    from members.access import can_follow_team

    audits = PhysicsAudit.objects.filter(team=team_id, returned_at__isnull=False).select_related("school")
    see_all = request.user.is_superuser or can_follow_team(request.user, team_id)
    if not see_all:
        audits = audits.filter(examiner=request.user)
    audits = list(audits.prefetch_related("reviews").order_by("-returned_at"))

    names = dict(MemberAccess.objects.values_list("user_id", "member__name"))
    for a in audits:
        a.returner = "مدير النظام" if (a.returned_by and a.returned_by.is_superuser) else names.get(a.returned_by_id, "")
        a.examiner_name = names.get(a.examiner_id, "")
        a.history = list(a.reviews.all())

    return render(request, "dashboard/returned_forms.html", {
        "team": team,
        "page_title": "الاستمارات المُرجعة",
        "audits": audits,
        "see_all": see_all,
    })


def resubmit(audit, user, request=None):
    """إعادة إرسال استمارة مُرجعة بعد تعديلها (تُستدعى عند الحفظ)."""
    from forms_library.models import PhysicsAudit

    from .audit import log_action

    now = timezone.now()
    returned_by = audit.returned_by
    PhysicsAudit.objects.filter(pk=audit.pk).update(returned_at=None, resubmitted_at=now)
    add_review(audit, "resubmitted", user)
    log_action("update", target_type="إعادة إرسال استمارة", target_id=audit.pk,
               description=f"أُعيد إرسالها بعد التعديل: {audit}", team=audit.team)
    link = ""
    if request is not None:
        link = request.build_absolute_uri(reverse("approvals", args=[audit.team]))
    _notify(
        user, returned_by,
        f"✔ أُعيد إرسال استمارة بعد التعديل: {audit.get_subject_display()} – {audit.teacher_name}",
        f"عدّل الفاحص الاستمارة التي أرجعتها وأعاد إرسالها للاعتماد.\n"
        f"المادة: {audit.get_subject_display()}\nالمعلم: {audit.teacher_name}\n\n"
        f"صفحة الاعتماد: {link}",
    )
