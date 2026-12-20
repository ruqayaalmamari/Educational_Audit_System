"""صفحة «مهام الاعتماد»: كل ما ينتظر اعتماد المشرف العام (أو رئيس الفريق) في مكان واحد."""

from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import render
from django.urls import reverse

from members.models import MemberAccess


def _viewer(user):
    if user.is_superuser:
        return "admin", None
    access = MemberAccess.objects.select_related("member").filter(user=user).first()
    if access is None:
        return None, None
    return access.member.role, access.member.team


def can_see_tasks(user):
    role, _team = _viewer(user)
    return role in ("admin", "supervisor", "leader")


def show_in_nav(user):
    """رابط «مهام الاعتماد» في القائمة الرئيسية: للمشرف العام ومدير النظام فقط."""
    role, _team = _viewer(user)
    return role in ("admin", "supervisor")


def team_report_status(team_id):
    """
    حالة اعتماد آخر تقرير ختامي وآخر كشف تعديل درجات للفريق:
    - التقرير الختامي: انتظار الرئيس المتبقي ← انتظار المشرف العام ← تم الاعتماد.
    - كشف تعديل الدرجات: انتظار رئيس الفريق ← انتظار المشرف العام ← تم الاعتماد.
    """
    from .final_report import SCHOOL_TYPES, team_school_type
    from .models import FinalReport, ReportSignoff
    from .report_signoff import REPORT

    result = {"final": {"code": "none", "label": ""}, "grades": {"code": "none", "label": ""}}

    school_type = team_school_type(team_id)
    rep = FinalReport.objects.filter(school_type=school_type).order_by("-academic_year", "-semester").first()
    if rep:
        sigs = rep.signatures or {}
        if "supervisor" in sigs:
            result["final"] = {"code": "done", "at": _time(sigs.get("supervisor")), "label": ""}
        else:
            teams = SCHOOL_TYPES.get(school_type, {}).get("teams", ())
            signed = [t for t in teams if f"leader_{t}" in sigs]
            remaining = [t for t in teams if f"leader_{t}" not in sigs]
            if remaining and signed:
                label = "رئيس " + " و".join(str(t) for t in remaining)
            elif not remaining:
                label = "المشرف العام"
            else:
                label = ""
            result["final"] = {"code": "waiting", "label": label}

    rec = ReportSignoff.objects.filter(report=REPORT, team=team_id).order_by("-academic_year", "-semester").first()
    if rec:
        sigs = rec.signatures or {}
        if "supervisor" in sigs:
            result["grades"] = {"code": "done", "at": _time(sigs.get("supervisor")), "label": ""}
        elif "leader" in sigs:
            result["grades"] = {"code": "waiting", "label": "المشرف العام"}
        else:
            result["grades"] = {"code": "waiting", "label": ""}
        result["grades_url_query"] = f"?year={rec.academic_year}&semester={rec.semester}"
    return result


def _time(entry):
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime

    dt = parse_datetime((entry or {}).get("at", "")) if entry else None
    return timezone.localtime(dt) if dt and timezone.is_aware(dt) else dt


@login_required(login_url="/login/")
def approval_tasks(request):
    from .final_report import SCHOOL_TYPES, report_signers
    from .models import FinalReport, ReportSignoff
    from .report_signoff import REPORT
    from .views import TEAMS

    role, my_team = _viewer(request.user)
    if role not in ("admin", "supervisor", "leader"):
        raise PermissionDenied("مهام الاعتماد لرئيس الفريق والمشرف العام")

    team_names = {t["id"]: t["name"] for t in TEAMS}
    my_slot = "supervisor" if role == "supervisor" else ("leader" if role == "leader" else None)

    # ---------------- كشوف تعديل الدرجات ----------------
    grades = []
    records = ReportSignoff.objects.filter(report=REPORT).order_by("-academic_year", "-semester", "team")
    if role == "leader":
        records = records.filter(team=my_team)
    for rec in records:
        sigs = rec.signatures or {}
        leader_ok, sup_ok = "leader" in sigs, "supervisor" in sigs
        if sup_ok:
            state = "done"
        elif role == "supervisor" and leader_ok:
            state = "mine"
        elif role == "leader" and not leader_ok:
            state = "mine"
        elif role == "admin" and leader_ok:
            state = "waiting"
        else:
            state = "waiting"
        grades.append({
            "id": rec.pk,
            "team_name": team_names.get(rec.team, f"الفريق {rec.team}"),
            "year": rec.academic_year,
            "semester_name": "الثاني" if rec.semester == "second" else "الأول",
            "leader_ok": leader_ok,
            "leader_at": _time(sigs.get("leader")),
            "sup_ok": sup_ok,
            "sup_at": _time(sigs.get("supervisor")),
            "state": state,
            "url": reverse("grade_adjustments_names", args=[rec.team]) + "?" + urlencode(
                {"year": rec.academic_year, "semester": rec.semester}
            ) + "#signoff",
        })

    # ---------------- التقارير الختامية ----------------
    finals = []
    reports = FinalReport.objects.order_by("-academic_year", "-semester", "school_type")
    if role == "leader":
        types = [k for k, v in SCHOOL_TYPES.items() if my_team in v["teams"]]
        reports = reports.filter(school_type__in=types)
    for rep in reports:
        signers = report_signers(rep.school_type, rep)
        sigs = rep.signatures or {}
        leaders_ok = all(s["signed"] for s in signers if not s["is_supervisor"])
        sup_ok = "supervisor" in sigs
        my_key = f"leader_{my_team}" if role == "leader" else ("supervisor" if role == "supervisor" else None)
        if sup_ok:
            state = "done"
        elif role == "supervisor" and leaders_ok:
            state = "mine"
        elif role == "leader" and my_key not in sigs:
            state = "mine"
        else:
            state = "waiting"
        finals.append({
            "id": rep.pk,
            "label": SCHOOL_TYPES[rep.school_type]["label"],
            "year": rep.academic_year,
            "semester_name": "الثاني" if rep.semester == "second" else "الأول",
            "signers": signers,
            "state": state,
            "url": reverse("final_report", args=[rep.school_type]) + "?" + urlencode(
                {"year": rep.academic_year, "semester": rep.semester}
            ),
        })

    tab = request.GET.get("tab", "mine")
    if tab not in ("mine", "waiting", "done", "all"):
        tab = "mine"

    def pick(items):
        return items if tab == "all" else [x for x in items if x["state"] == tab]

    counts = {
        key: sum(1 for x in grades + finals if x["state"] == key)
        for key in ("mine", "waiting", "done")
    }
    counts["all"] = len(grades) + len(finals)

    return render(request, "dashboard/approval_tasks.html", {
        "team": {"name": "مهام الاعتماد", "scope": "التقارير والكشوف التي تحتاج اعتمادك"},
        "page_title": "مهام الاعتماد",
        "nav_active": "tasks",
        "tab": tab,
        "grades": pick(grades),
        "finals": pick(finals),
        "counts": counts,
        "role": role,
        "my_slot": my_slot,
        "can_unsign": role in ("admin", "supervisor"),
    })


@login_required(login_url="/login/")
def unsign_task(request):
    """إلغاء الاعتماد النهائي (توقيع المشرف العام) من صفحة مهام الاعتماد."""
    from django.contrib import messages
    from django.shortcuts import get_object_or_404, redirect

    from .audit import log_action
    from .models import FinalReport, ReportSignoff

    back = reverse("approval_tasks") + "?tab=" + (request.POST.get("tab") or "done")
    if request.method != "POST":
        return redirect(back)
    role, _team = _viewer(request.user)
    if role not in ("admin", "supervisor"):
        raise PermissionDenied("إلغاء الاعتماد للمشرف العام فقط")

    kind = request.POST.get("kind")
    obj_id = request.POST.get("id", "")
    model = ReportSignoff if kind == "grades" else FinalReport if kind == "final" else None
    if model is None or not obj_id.isdigit():
        raise PermissionDenied()
    obj = get_object_or_404(model, pk=int(obj_id))
    sigs = dict(obj.signatures or {})
    if "supervisor" not in sigs:
        messages.error(request, "هذا العنصر غير معتمد نهائيًا.")
        return redirect(back)
    sigs.pop("supervisor")
    obj.signatures = sigs
    if model is FinalReport:
        obj.save(update_fields=["signatures", "updated_at"])
        label = "التقرير الختامي"
    else:
        obj.save(update_fields=["signatures"])
        label = "كشف تعديل الدرجات"
    log_action("update", target_type=f"إلغاء اعتماد {label}", target_id=obj.pk,
               description=f"إلغاء اعتماد المشرف العام: {obj}")
    messages.success(request, f"تم إلغاء اعتماد {label}، وعاد إلى «بانتظار اعتمادك».")
    return redirect(reverse("approval_tasks") + "?tab=mine")
