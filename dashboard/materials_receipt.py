"""
كشف استلام المواد للجنة الفحص والتدقيق التجميعي:
يُبنى تلقائيًا من خطة زيارات الفريق (اليوم والتاريخ والمدرسة) والعام والفصل،
ويضع المقرر ✔ أو ✖ لكل مادة، ويكتب الملاحظة. الاسم والتوقيع لممثل المدرسة على النسخة المطبوعة.
"""

import json
from collections import OrderedDict

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import render

from .visit_plan import WEEKDAYS, can_edit_plan, can_view_plan

# أعمدة المواد بعناوين الكشف الرسمي
COLUMNS = [
    ("islamic_education", "التربية الإسلامية"),
    ("arabic_language", "اللغة العربية"),
    ("advanced_math", "الرياضيات المتقدمة"),
    ("basic_math", "الرياضيات الأساسية"),
    ("english_core", "اللغة الإنجليزية"),
    ("english_elective", "مهارات اللغة الإنجليزية"),
    ("biology", "الأحياء"),
    ("physics", "الفيزياء"),
    ("chemistry", "الكيمياء"),
    ("environmental_science", "العلوم البيئية"),
    ("social_studies", "هذا وطني"),
    ("geography", "الجغرافيا والتقنيات الحديثة"),
    ("history", "العالم من حولي"),
    ("ict", "تقنية المعلومات"),
    ("fine_arts", "الفنون التشكيلية"),
    ("music", "المهارات الموسيقية"),
    ("school_sports", "الرياضة المدرسية"),
]
KEYS = {k for k, _ in COLUMNS}
SUBROWS = [("r1", "استلام"), ("r2", "تسليم")]


def _period(request, team_id):
    from .views import _grade_report_data

    data = _grade_report_data(request, team_id)
    return data


@login_required(login_url="/login/")
def materials_receipt(request, team_id):
    from schools.models import MaterialsReceipt, SchoolVisit, TeacherRoster

    from .audit import log_action
    from .views import TEAMS

    team = next((t for t in TEAMS if t["id"] == team_id), None)
    if team is None:
        raise Http404("الفريق غير موجود")
    if not can_view_plan(request.user, team_id):
        raise PermissionDenied("كشف استلام المواد لأعضاء الفريق والمشرف العام")
    # الفاحصون يطّلعون فقط، والتعديل للمقرر ورئيس الفريق والمشرف العام ومدير النظام
    can_edit = can_edit_plan(request.user, team_id)

    data = _period(request, team_id)
    year, semester = data["academic_year"], data["semester"]

    # حفظ فوري (من الصفحة) لعلامة مادة أو للملاحظة
    if request.method == "POST":
        if not can_edit:
            return JsonResponse({"ok": False, "error": "للاطلاع فقط"}, status=403)
        try:
            payload = json.loads(request.body or "{}")
        except ValueError:
            return JsonResponse({"ok": False}, status=400)
        visit = SchoolVisit.objects.filter(team=team_id, school_id=payload.get("school")).select_related("school").first()
        if visit is None:
            return JsonResponse({"ok": False, "error": "المدرسة ليست في خطة الفريق"}, status=400)
        rec, _ = MaterialsReceipt.objects.get_or_create(
            school=visit.school, academic_year=year, semester=semester
        )
        resp = {"ok": True}
        if "note" in payload:
            rec.note = str(payload.get("note") or "")[:1000]
        elif "rep_name" in payload:
            rec.rep_name = str(payload.get("rep_name") or "").strip()[:200]
        elif "rep_sig" in payload:
            mode = payload.get("rep_sig")
            if mode == "electronic":
                import base64

                from django.utils import timezone

                data = str(payload.get("data") or "")
                prefix = "data:image/png;base64,"
                try:
                    raw = base64.b64decode(data[len(prefix):], validate=True) if data.startswith(prefix) else b""
                except Exception:
                    raw = b""
                if not (raw.startswith(b"\x89PNG") and 200 < len(raw) <= 600 * 1024):
                    return JsonResponse({"ok": False, "error": "توقيع غير صالح"}, status=400)
                rec.rep_signature, rec.rep_sig_mode, rec.rep_signed_at = raw, "electronic", timezone.now()
            elif mode == "paper":
                rec.rep_signature, rec.rep_sig_mode, rec.rep_signed_at = None, "paper", None
            else:
                rec.rep_signature, rec.rep_sig_mode, rec.rep_signed_at = None, "", None
        else:
            row, key, val = payload.get("row"), payload.get("subject"), payload.get("value", "")
            if row not in dict(SUBROWS) or key not in KEYS or val not in ("", "y", "n"):
                return JsonResponse({"ok": False}, status=400)
            marks = rec.marks or {}
            marks.setdefault(row, {})
            if val:
                marks[row][key] = val
            else:
                marks[row].pop(key, None)
            rec.marks = marks
        rec.updated_by = request.user
        rec.save()
        log_action("update", target_type="كشف استلام المواد", target_id=rec.pk,
                   description=f"{visit.school.name}", team=team_id)
        return JsonResponse(resp)

    visits = list(
        SchoolVisit.objects.filter(team=team_id).select_related("school").order_by("visit_date", "order", "id")
    )
    recs = {
        r.school_id: r for r in MaterialsReceipt.objects.filter(
            school_id__in=[v.school_id for v in visits], academic_year=year, semester=semester
        )
    }
    # المواد التي لها معلمون في كشف المدرسة (البقية تظهر رمادية)
    has_subject = {}
    for sid, fam in TeacherRoster.objects.filter(team=team_id, excluded=False, reserve=False).values_list("school_id", "family"):
        has_subject.setdefault(sid, set()).add(fam)

    from schools.models import SchoolRepresentative

    reps = {}
    for r in SchoolRepresentative.objects.filter(school_id__in=[v.school_id for v in visits]):
        reps.setdefault(r.school_id, []).append(r)

    def sig_uri(rec):
        import base64

        if rec is None or not rec.rep_signature:
            return ""
        return "data:image/png;base64," + base64.b64encode(bytes(rec.rep_signature)).decode()

    days = OrderedDict()
    done_schools = 0
    for v in visits:
        rec = recs.get(v.school_id)
        marks = rec.marks if rec else {}
        subs = has_subject.get(v.school_id)
        rows = []
        for rk, rlabel in SUBROWS:
            rows.append({
                "key": rk, "label": rlabel,
                "cells": [
                    {"key": k, "val": (marks.get(rk) or {}).get(k, ""),
                     "na": bool(subs) and k not in subs}
                    for k, _ in COLUMNS
                ],
            })
        marked = sum(1 for r in rows for c in r["cells"] if c["val"])
        if marked:
            done_schools += 1
        day = days.setdefault(v.visit_date, {
            "date": v.visit_date, "weekday": WEEKDAYS[v.visit_date.weekday()], "schools": [],
        })
        school_reps = reps.get(v.school_id, [])
        rep_name = rec.rep_name if rec else ""
        day["schools"].append({
            "school": v.school, "rows": rows, "note": rec.note if rec else "", "marked": marked,
            "reps": school_reps, "rep_name": rep_name,
            "rep_manual": bool(rep_name) and rep_name not in {r.name for r in school_reps},
            "sig_mode": rec.rep_sig_mode if rec else "", "sig_uri": sig_uri(rec),
        })

    return render(request, "dashboard/materials_receipt.html", {
        **data,
        "team": {"id": team_id, "name": team["name"], "scope": team["scope"]},
        "team_id": team_id,
        "team_no": team_id,
        "page_title": "كشف استلام المواد",
        "can_edit": can_edit,
        "columns": COLUMNS,
        "days": list(days.values()),
        "schools_total": len(visits),
        "done_schools": done_schools,
        "year_label": __import__("dashboard.years", fromlist=["x"]).ar_year(year),
    })
