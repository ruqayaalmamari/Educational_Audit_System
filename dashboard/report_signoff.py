"""
اعتماد كشف تعديل الدرجات: يوقّع رئيس الفريق أولًا ثم المشرف العام (اعتماد نهائي).
- يُحفظ لكل فريق وعام وفصل.
- إذا تغيّرت بيانات الكشف بعد التوقيع (أُضيفت أو عُدّلت حالات) تُلغى التواقيع تلقائيًا.
- يظهر توقيع كل منهما في الكشف المطبوع بجانب اسمه.
"""

import base64
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_POST

from .models import ReportSignoff

REPORT = "grade_adjustments"
SLOTS = [
    ("leader", "رئيس الفريق"),
    ("supervisor", "المشرف العام على أعمال الفحص والتدقيق"),
]


def fingerprint(adjustments):
    """بصمة بيانات الكشف: تتغير إذا أُضيفت حالة أو حُذفت أو عُدّلت استمارتها."""
    ids = sorted(a.id for a in adjustments)
    latest = max((a.audit.updated_at for a in adjustments), default=None)
    return f"{len(ids)}:{sum(ids)}:{latest.isoformat() if latest else ''}"


def signer_key(user, team_id):
    from members.models import MemberAccess

    if not user.is_authenticated or user.is_superuser:
        return None
    access = MemberAccess.objects.select_related("member").filter(user=user).first()
    if access is None:
        return None
    if access.member.role == "supervisor":
        return "supervisor"
    if access.member.role == "leader" and access.member.team == team_id:
        return "leader"
    return None


def _signer_users(team_id):
    from members.models import MemberAccess

    users = {}
    leader = MemberAccess.objects.select_related("user").filter(
        member__team=team_id, member__role="leader"
    ).order_by("member__list_order").first()
    supervisor = MemberAccess.objects.select_related("user").filter(
        member__role="supervisor"
    ).order_by("member__list_order").first()
    users["leader"] = leader.user if leader else None
    users["supervisor"] = supervisor.user if supervisor else None
    return users


def signoff_state(request, data, team_id):
    """حالة اعتماد الكشف للعرض، مع إلغاء التواقيع إذا تغيّرت البيانات."""
    record = ReportSignoff.objects.filter(
        report=REPORT, team=team_id,
        academic_year=data["academic_year"], semester=data["semester"],
    ).first()
    changed = False
    current = fingerprint(data["adjustments"])
    if record and record.signatures and record.fingerprint != current:
        record.signatures = {}
        record.fingerprint = current
        record.save(update_fields=["signatures", "fingerprint", "updated_at"])
        changed = True

    sigs = (record.signatures if record else None) or {}
    names = {"leader": getattr(data.get("leader"), "name", ""), "supervisor": getattr(data.get("supervisor"), "name", "")}
    slots = []
    for key, label in SLOTS:
        entry = sigs.get(key) or {}
        at = parse_datetime(entry.get("at", "")) if entry else None
        slots.append({
            "key": key,
            "label": label,
            "name": names.get(key, ""),
            "signed": bool(entry),
            "at": timezone.localtime(at) if at and timezone.is_aware(at) else at,
        })
    from .signatures import signature_bytes

    return {
        "slots": slots,
        "locked": "supervisor" in sigs,
        "leader_signed": "leader" in sigs,
        "my_key": signer_key(request.user, team_id),
        "has_my_signature": signature_bytes(request.user) is not None if request.user.is_authenticated else False,
        "changed": changed,
        "any": bool(sigs),
        "total": data["total"],
    }


def signature_images(data, team_id):
    """صور التواقيع (data URI) لمن وقّع، لوضعها في الكشف المطبوع."""
    from .signatures import signature_bytes

    record = ReportSignoff.objects.filter(
        report=REPORT, team=team_id,
        academic_year=data["academic_year"], semester=data["semester"],
    ).first()
    if not record or not record.signatures or record.fingerprint != fingerprint(data["adjustments"]):
        return {}
    users = _signer_users(team_id)
    images = {}
    for key in record.signatures:
        raw = signature_bytes(users.get(key))
        if raw:
            images[key] = "data:image/png;base64," + base64.b64encode(raw).decode()
    return images


@login_required(login_url="/login/")
@require_POST
def signoff_action(request, team_id):
    from .audit import log_action
    from .signatures import signature_bytes
    from .views import _grade_report_data

    data = _grade_report_data(request, team_id)
    back = reverse("grade_adjustments_names", args=[team_id]) + "?" + urlencode(
        {"year": data["academic_year"], "semester": data["semester"]}
    ) + "#signoff"

    action = request.POST.get("action", "")
    record, _ = ReportSignoff.objects.get_or_create(
        report=REPORT, team=team_id,
        academic_year=data["academic_year"], semester=data["semester"],
        defaults={"signatures": {}, "fingerprint": fingerprint(data["adjustments"])},
    )
    sigs = dict(record.signatures or {})
    current = fingerprint(data["adjustments"])
    if sigs and record.fingerprint != current:
        sigs = {}

    if action == "reset":
        if not request.user.is_superuser:
            raise PermissionDenied()
        sigs = {}
        messages.success(request, "أُلغيت جميع تواقيع الكشف.")
    else:
        key = signer_key(request.user, team_id)
        if key is None:
            raise PermissionDenied("اعتماد الكشف لرئيس الفريق والمشرف العام")
        if action == "sign":
            if not data["total"]:
                messages.error(request, "لا توجد حالات تعديل في هذا الكشف لاعتمادها.")
                return redirect(back)
            if "supervisor" in sigs:
                messages.error(request, "الكشف معتمد نهائيًا.")
                return redirect(back)
            if key == "supervisor" and "leader" not in sigs:
                messages.error(request, "يعتمد المشرف العام بعد اعتماد رئيس الفريق.")
                return redirect(back)
            if signature_bytes(request.user) is None:
                messages.error(request, "أضف توقيعك أولًا من صفحة «توقيعي».")
                return redirect(back)
            sigs[key] = {"user_id": request.user.id, "at": timezone.now().isoformat()}
            messages.success(
                request,
                "تم اعتماد الكشف نهائيًا." if key == "supervisor" else "تم اعتماد الكشف وتوقيعه.",
            )
        elif action == "unsign":
            if key not in sigs:
                messages.error(request, "لم توقّع على هذا الكشف.")
                return redirect(back)
            if key == "leader" and "supervisor" in sigs:
                messages.error(request, "الكشف معتمد نهائيًا من المشرف العام؛ لا يمكن سحب التوقيع.")
                return redirect(back)
            sigs.pop(key)
            messages.success(request, "تم سحب توقيعك.")
        else:
            raise PermissionDenied()

    record.signatures = sigs
    record.fingerprint = current
    record.save()
    log_action(
        "update", target_type="اعتماد كشف تعديل الدرجات", target_id=record.pk,
        description=f"{action}: الفريق {team_id} – {data['academic_year']} – الفصل {data['semester_name']}",
        team=team_id,
    )
    return redirect(back)


def pending_signoffs_for(user):
    """كشوف تعديل الدرجات بانتظار اعتماد المستخدم (رئيس الفريق أو المشرف العام)."""
    from members.models import MemberAccess

    if not user.is_authenticated or user.is_superuser:
        return []
    access = MemberAccess.objects.select_related("member").filter(user=user).first()
    if access is None:
        return []
    role, team = access.member.role, access.member.team
    from .views import TEAMS

    names = {t["id"]: t["name"] for t in TEAMS}
    result = []
    for rec in ReportSignoff.objects.filter(report=REPORT).order_by("-academic_year", "-semester", "team"):
        sigs = rec.signatures or {}
        if role == "supervisor" and "leader" in sigs and "supervisor" not in sigs:
            pass
        else:
            continue
        result.append({
            "team": rec.team,
            "team_name": names.get(rec.team, f"الفريق {rec.team}"),
            "year": rec.academic_year,
            "semester": rec.semester,
            "semester_name": "الثاني" if rec.semester == "second" else "الأول",
            "url": reverse("grade_adjustments_names", args=[rec.team]) + "?" + urlencode(
                {"year": rec.academic_year, "semester": rec.semester}
            ) + "#signoff",
        })
    return result
