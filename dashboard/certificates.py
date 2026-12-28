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
                                         "refused": 0, "subjects": set(), "last": None})
        if getattr(a, "teacher_refused_at", None):
            s["refused"] += 1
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
        (eligible if not s["notes"] and not s["adjust"] and not s["refused"] else others).append(s)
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
    from .visit_plan import can_edit_plan

    year, sem = _period(d)
    return render(request, "dashboard/certificates.html", {
        **d, "year_key": year, "pub": publication(team_id, year, sem), "can_publish": can_edit_plan(request.user, team_id),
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
    year_display = _year_display(d["academic_year"])
    return render(request, "dashboard/certificates_print.html", {
        **d, "items": items, "team_name": team["name"], "today": timezone.localdate(), "year_display": year_display,
    })


# ---------------------------------------------------------------- نشر الشهادات في بوابة المدارس
def _period(d):
    from .years import year_key

    return year_key(d["academic_year"]), d["semester"]


def publication(team_id, year, semester):
    from schools.models import CertificatePublication

    return CertificatePublication.objects.filter(team=team_id, year=year, semester=semester).first()


@login_required(login_url="/login/")
def certificates_publish(request, team_id):
    """نشر شهادات الفريق للعام والفصل المختارين في بوابة المدارس أو إلغاء نشرها (المقرر والرئيس والمشرف والمدير)."""
    from django.contrib import messages
    from django.shortcuts import redirect
    from django.urls import reverse
    from django.utils.http import urlencode

    from schools.models import CertificatePublication

    from .visit_plan import can_edit_plan

    _team(team_id)
    if request.method != "POST" or not can_edit_plan(request.user, team_id):
        raise PermissionDenied("النشر للمقرر ورئيس الفريق والمشرف العام ومدير النظام")
    year, sem = request.POST.get("year_key", ""), request.POST.get("semester", "")
    if sem not in SEMESTER_NAMES or not year:
        raise Http404
    if request.POST.get("action") == "unpublish":
        CertificatePublication.objects.filter(team=team_id, year=year, semester=sem).delete()
        messages.success(request, "أُلغي نشر الشهادات في بوابة المدارس.")
    else:
        by = (request.user.get_full_name() or request.user.username)[:150]
        CertificatePublication.objects.get_or_create(team=team_id, year=year, semester=sem, defaults={"published_by": by})
        messages.success(request, "نُشرت الشهادات: تظهر المدارس المتميزة الآن في بوابة المدارس، وتستطيع كل مدرسة طباعة شهادتها.")
    return redirect(reverse("certificates", args=[team_id]) + "?" + urlencode({"year": f"{year}م", "semester": sem}))


def _year_display(academic_year):
    import re

    yrs = re.findall(r"\d{4}", academic_year or "")
    return f"{yrs[1]}/{yrs[0]}م" if len(yrs) == 2 else academic_year


def published_data(year, semester, preview=False):
    """المدارس المتميزة في كل الفرق المنشورة شهاداتها لعام وفصل (للبوابة العامة، دون أي تفاصيل عن غير المستحقين).
    في المعاينة (لمستخدمي النظام فقط) تُعرض كل الفرق التي لها استمارات، منشورة أو لا."""
    from types import SimpleNamespace

    from schools.models import CertificatePublication

    from .views import TEAMS

    pubs = {p.team: p for p in CertificatePublication.objects.filter(year=year, semester=semester)}
    teams = []
    for team in TEAMS:
        pub = pubs.get(team["id"])
        if not pub and not preview:
            continue
        d = certificate_data(SimpleNamespace(GET={"year": f"{year}م", "semester": semester}), team["id"])
        if _period(d) != (year, semester):  # لا استمارات للفريق في هذا العام
            continue
        teams.append({"team": team, "eligible": d["eligible"], "audited": d["audited_total"],
                      "published_at": pub.published_at if pub else None,
                      "audited_ids": {x["school"].pk for x in d["eligible"] + d["others"]}})
    return teams


def audit_periods():
    """كل الأعوام والفصول التي لها استمارات فحص (للمعاينة)، الأحدث أولًا."""
    from forms_library.models import PhysicsAudit

    from .years import year_key

    rows = {(year_key(y), s) for y, s in PhysicsAudit.objects.values_list("academic_year", "semester").distinct()
            if year_key(y) and s in SEMESTER_NAMES}
    return sorted(rows, key=lambda p: (p[0], p[1] == "second"), reverse=True)


def published_periods():
    """الأعوام والفصول المنشورة، الأحدث أولًا."""
    from schools.models import CertificatePublication

    rows = CertificatePublication.objects.values_list("year", "semester").distinct()
    return sorted(set(rows), key=lambda p: (p[0], p[1] == "second"), reverse=True)
