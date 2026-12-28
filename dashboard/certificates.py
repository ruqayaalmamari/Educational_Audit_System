"""شهادات الشكر والتقدير للمدارس التي لم تُسجَّل لها أي ملحوظة فنية أو حالة تعديل درجة."""

from collections import defaultdict

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import render
from django.utils import timezone

from .visit_plan import can_view_plan

SEMESTER_NAMES = {"first": "الأول", "second": "الثاني"}


def certificate_data(request, team_id):
    """المدارس المستحقة (فُحصت ولا ملحوظات ولا تعديل درجات) وغير المستحقة مع السبب، للعام والفصل المختارين."""
    from forms_library.models import PhysicsAudit, PhysicsGradeAdjustment
    from forms_library.subject_forms import get_audit_notes

    from .views import _grade_report_data

    data = _grade_report_data(request, team_id)  # يحدد العام والفصل ومعرّفات استماراتهما
    audits = list(PhysicsAudit.objects.filter(id__in=data["audit_ids"]).exclude(school=None).select_related("school"))
    adj_count = defaultdict(int)
    for audit_id in PhysicsGradeAdjustment.objects.filter(audit_id__in=data["audit_ids"]).values_list("audit_id", flat=True):
        adj_count[audit_id] += 1

    per = {}
    for a in audits:
        s = per.setdefault(a.school_id, {"school": a.school, "forms": 0, "teachers": set(), "notes": 0, "adjust": 0,
                                         "subjects": set(), "last": None})
        s["forms"] += 1
        s["teachers"].add((a.teacher_file_number or a.teacher_name or str(a.id)).strip())
        s["subjects"].add(a.get_subject_display())
        s["notes"] += sum(1 for t in get_audit_notes(a) if (t or "").strip())
        s["adjust"] += adj_count.get(a.id, 0)
        if a.visit_date and (s["last"] is None or a.visit_date > s["last"]):
            s["last"] = a.visit_date

    eligible, others = [], []
    for s in sorted(per.values(), key=lambda x: x["school"].name or ""):
        s["teachers"] = len(s["teachers"])
        s["subjects"] = sorted(s["subjects"])
        (eligible if not s["notes"] and not s["adjust"] else others).append(s)
    return {**data, "eligible": eligible, "others": others, "audited_total": len(eligible) + len(others),
            "semester_name": SEMESTER_NAMES.get(data["semester"], data["semester"])}


def _team(team_id):
    from .views import TEAMS

    team = next((t for t in TEAMS if t["id"] == team_id), None)
    if team is None:
        raise Http404("الفريق غير موجود")
    return team


@login_required(login_url="/login/")
def certificates(request, team_id):
    team = _team(team_id)
    if not can_view_plan(request.user, team_id):
        raise PermissionDenied("الشهادات لأعضاء الفريق والمشرف العام")
    d = certificate_data(request, team_id)
    return render(request, "dashboard/certificates.html", {
        **d,
        "team": {"id": team_id, "name": "شهادات الشكر والتقدير – " + team["name"], "scope": team["scope"]},
        "team_id": team_id, "team_name": team["name"], "page_title": "شهادات الشكر والتقدير",
    })


@login_required(login_url="/login/")
def certificates_print(request, team_id):
    """الشهادات للطباعة أو الحفظ PDF: شهادة لكل صفحة (مدرسة واحدة أو الجميع)."""
    team = _team(team_id)
    if not can_view_plan(request.user, team_id):
        raise PermissionDenied("الشهادات لأعضاء الفريق والمشرف العام")
    d = certificate_data(request, team_id)
    items = d["eligible"]
    sid = request.GET.get("school")
    if sid:
        items = [s for s in items if str(s["school"].pk) == sid]
    # العام بالترتيب الصحيح عند القراءة من اليمين: «2026/2027م» يُكتب منطقيًا 2027/2026 ليظهر 2026 أولًا من اليمين
    import re

    yrs = re.findall(r"\d{4}", d["academic_year"] or "")
    year_display = f"{yrs[1]}/{yrs[0]}م" if len(yrs) == 2 else d["academic_year"]
    return render(request, "dashboard/certificates_print.html", {
        **d, "items": items, "team_name": team["name"], "today": timezone.localdate(), "year_display": year_display,
    })
