"""
ملخص نتائج فحص المدرسة: يُعبّأ تلقائيًا من استمارات الفحص والتدقيق لكل مادة
(عدد الكشوف والمعلمين والدرجات المعدلة والاستمارات ذات الملحوظات وأسباب التعديل).
يفتحه المقرر ورئيس الفريق والمشرف العام ومدير النظام.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render

from .visit_plan import can_edit_plan, can_view_plan

# صفوف الاستمارة الرسمية بالترتيب، وكل صف يجمع مواد الاستمارات المقابلة (العادي وثنائي اللغة)
ROWS = [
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
    ("social_studies", "الدراسات الاجتماعية (هذا وطني)"),
    ("geography", "الجغرافيا والتقنيات الحديثة"),
    ("history", "العالم من حولي"),
    ("ict", "تقنية المعلومات"),
    ("fine_arts", "الفنون التشكيلية"),
    ("music", "المهارات الموسيقية"),
    ("school_sports", "الرياضة المدرسية"),
]

# المدارس الخاصة: كل مادة في صف مستقل كما تُحفظ في استمارات الفحص (ومنها ثنائية اللغة)، بأسماء عربية
PRIVATE_ROWS = [
    ("islamic_education", "التربية الإسلامية"),
    ("arabic_language", "اللغة العربية"),
    ("advanced_math", "الرياضيات المتقدمة"),
    ("advanced_math_bilingual", "الرياضيات المتقدمة – ثنائي اللغة"),
    ("basic_math", "الرياضيات الأساسية"),
    ("basic_math_bilingual", "الرياضيات الأساسية – ثنائي اللغة"),
    ("english_core", "اللغة الإنجليزية – الأساسية"),
    ("english_elective", "اللغة الإنجليزية – الاختيارية (مهارات)"),
    ("english_bilingual", "اللغة الإنجليزية – ثنائي اللغة"),
    ("biology", "الأحياء"),
    ("biology_bilingual", "الأحياء – ثنائي اللغة"),
    ("physics", "الفيزياء"),
    ("physics_bilingual", "الفيزياء – ثنائي اللغة"),
    ("chemistry", "الكيمياء"),
    ("chemistry_bilingual", "الكيمياء – ثنائي اللغة"),
    ("environmental_science", "العلوم البيئية"),
    ("social_studies", "الدراسات الاجتماعية (هذا وطني)"),
    ("geography", "الجغرافيا والتقنيات الحديثة"),
    ("history", "العالم من حولي"),
    ("ict", "تقنية المعلومات"),
    ("ict_bilingual", "تقنية المعلومات والاتصالات – ثنائي اللغة"),
    ("fine_arts", "الفنون التشكيلية"),
    ("music", "المهارات الموسيقية"),
    ("school_sports", "الرياضة المدرسية"),
]


def is_private_team(team_id):
    from .views import TEAMS

    team = next((t for t in TEAMS if t["id"] == team_id), {})
    return "الخاصة" in team.get("scope", "")


def rows_for(team_id):
    """صفوف الملخص ودالة تصنيف الاستمارة: الحكومية بالمادة المجمّعة، والخاصة بكل مادة كما هي."""
    from schools.roster import family_for_form

    if is_private_team(team_id):
        return PRIVATE_ROWS, (lambda subject: subject)
    return ROWS, family_for_form


REASON_HEADS = [
    "نقل الدرجة من الأداة إلى السجل",
    "رصد الدرجة",
    "تقدير الدرجة/ التصحيح",
    "خطأ في الجمع",
    "جبر درجة المجموع",
    "عدم توفر الدليل",
]


def school_roster_counts(school, rows_def, private=False):
    """{مفتاح صف الملخص: عدد المعلمين} من كشف معلمي المدرسة (دون الاحتياطي وغير الخاضعين للفحص).

    في المدارس الخاصة تُفصل المواد ثنائية اللغة في صفوفها (مثل الأحياء – ثنائي اللغة)."""
    from schools.models import TeacherRoster

    keys = {k for k, _ in rows_def}
    seen = {}
    for r in TeacherRoster.objects.filter(school=school, reserve=False, excluded=False).exclude(family=""):
        key = r.family
        if private and "ثنائ" in (r.subject or ""):
            for cand in (f"{key}_bilingual", key.split("_")[0] + "_bilingual"):  # english_core → english_bilingual
                if cand in keys:
                    key = cand
                    break
        if key not in keys:
            continue
        who = (r.file_number or "").strip().lstrip("0") or f"#{r.pk}"
        seen.setdefault(key, set()).add(who)
    return {k: len(v) for k, v in seen.items()}


def _reason_indexer():
    from forms_library.models import GradeAdjustmentReason

    from .views import LEGACY_REASONS, SUMMARY_REASONS

    lookup = {
        r.description.strip(): r.number - 1
        for r in GradeAdjustmentReason.objects.all()
        if 1 <= r.number <= 6
    }
    lookup.update(LEGACY_REASONS)
    lookup.update({text: i for i, text in enumerate(SUMMARY_REASONS)})

    def index(adj):
        value = (adj.adjustment_reason or "").strip()
        if value.isdigit() and 1 <= int(value) <= 6:
            return int(value) - 1
        return lookup.get(value)

    return index


def build_summary(audits, adjustments, overrides=None, rows_def=None, keyfn=None, roster_counts=None, teacher_overrides=None):
    """جدول الملخص لمجموعة استمارات مدرسة واحدة.

    roster_counts: {المادة: عدد معلميها في كشف معلمي المدرسة}؛ إن وُجد يُعرض في «عدد المعلمين»،
    وإلا يُعرض عدد المعلمين الذين لهم استمارات."""
    from forms_library.subject_forms import get_audit_notes
    from schools.roster import family_for_form

    rows_def = rows_def or ROWS
    family_for_form = keyfn or family_for_form
    index = _reason_indexer()
    rows = {key: {
        "key": key, "name": name, "sheets": 0, "teachers": set(), "adjusted": 0,
        "notes": 0, "reasons": [0] * 6, "other": 0,
    } for key, name in rows_def}

    for a in audits:
        row = rows.get(family_for_form(a.subject))
        if row is None:
            continue
        row["sheets"] += 1
        row["teachers"].add((a.teacher_file_number or "").strip() or f"#{(a.teacher_name or '').strip() or a.pk}")
        try:
            if any((n or "").strip() for n in get_audit_notes(a)):
                row["notes"] += 1
        except Exception:
            pass

    audit_family = {a.pk: family_for_form(a.subject) for a in audits}
    for adj in adjustments:
        row = rows.get(audit_family.get(adj.audit_id))
        if row is None:
            continue
        row["adjusted"] += 1
        i = index(adj)
        if i is None:
            row["other"] += 1
        else:
            row["reasons"][i] += 1

    out = []
    overrides = overrides or {}
    for key, _name in rows_def:
        r = rows[key]
        r["audited"] = len(r["teachers"])
        r["teachers"] = roster_counts.get(key, 0) if roster_counts is not None else r["audited"]
        r["teachers_auto"] = r["teachers"]
        # عدد المعلمين قابل للتعديل من المقرر ورئيس الفريق عند اختلافه عن الكشف (فارغ = يعود للكشف)
        r["teachers_edited"] = key in (teacher_overrides or {})
        if r["teachers_edited"]:
            r["teachers"] = teacher_overrides[key]
        r["forms"] = r["sheets"]
        # كشوف الدرجات = عدد المعلمين المفحوصين افتراضيًا، ويمكن للمقرر ورئيس الفريق تعديله
        if key in overrides:
            r["sheets"] = overrides[key]
            r["sheets_edited"] = True
        else:
            r["sheets"] = r["audited"]
            r["sheets_edited"] = False
        r["empty"] = r["forms"] == 0 and not r["sheets_edited"]
        out.append(r)
    totals = {
        "sheets": sum(r["sheets"] for r in out),
        "teachers": sum(r["teachers"] for r in out),
        "adjusted": sum(r["adjusted"] for r in out),
        "notes": sum(r["notes"] for r in out),
        "reasons": [sum(r["reasons"][i] for r in out) for i in range(6)],
        "other": sum(r["other"] for r in out),
    }
    return out, totals


@login_required(login_url="/login/")
def school_summary(request, team_id):
    from forms_library.models import PhysicsAudit, PhysicsGradeAdjustment
    from schools.models import School, SchoolYearInfo

    from .views import _grade_report_data

    if not can_view_plan(request.user, team_id):
        raise PermissionDenied("ملخص المدرسة لأعضاء الفريق والمشرف العام")
    can_edit = can_edit_plan(request.user, team_id)

    data = _grade_report_data(request, team_id)
    year = data["academic_year"]
    audit_ids = data["audit_ids"]

    # مدارس الفريق مع عدد استمارات كل مدرسة في الفصل المختار
    counts = {}
    for sid in PhysicsAudit.objects.filter(id__in=audit_ids).values_list("school_id", flat=True):
        counts[sid] = counts.get(sid, 0) + 1
    schools = list(School.objects.filter(team=team_id).order_by("name"))
    for s in schools:
        s.forms = counts.get(s.id, 0)
    with_forms = [s for s in schools if s.forms]

    school_id = request.GET.get("school") or request.POST.get("school") or ""
    school = next((s for s in schools if str(s.id) == str(school_id)), None)
    if school is None and with_forms:
        school = with_forms[0]

    if request.method == "POST" and request.content_type == "application/json":
        import json

        from django.http import JsonResponse

        if not can_edit:
            return JsonResponse({"ok": False}, status=403)
        try:
            payload = json.loads(request.body or "{}")
        except ValueError:
            return JsonResponse({"ok": False}, status=400)
        sch = next((s for s in schools if str(s.id) == str(payload.get("school"))), None)
        key = payload.get("subject")
        if sch is None or key not in dict(rows_for(team_id)[0]):
            return JsonResponse({"ok": False}, status=400)
        info, _ = SchoolYearInfo.objects.get_or_create(school=sch, academic_year=year)
        ov = info.sheets_override or {}
        # كشوف الدرجات لكل فصل، وعدد المعلمين للعام كله
        sem = ov.setdefault("_teachers" if payload.get("kind") == "teachers" else data["semester"], {})
        raw = str(payload.get("value", "")).strip()
        if raw.isdigit():
            sem[key] = int(raw)
        else:
            sem.pop(key, None)  # فارغ = يعود لعدد المعلمين
        info.sheets_override = ov
        info.save()
        return JsonResponse({"ok": True})

    if request.method == "POST" and school is not None:
        if not can_edit:
            raise PermissionDenied("تعديل عدد الطلبة للمقرر ورئيس الفريق")
        raw = (request.POST.get("students_count") or "").strip()
        info, _ = SchoolYearInfo.objects.get_or_create(school=school, academic_year=year)
        info.students_count = int(raw) if raw.isdigit() else None
        info.save()
        messages.success(request, f"حُفظ عدد طلبة «{school.name}».")
        return redirect(request.get_full_path())

    rows, totals, students, students_db, students_manual = [], None, None, 0, None
    if school is not None:
        audits = list(PhysicsAudit.objects.filter(id__in=audit_ids, school=school))
        adjustments = list(PhysicsGradeAdjustment.objects.filter(audit__in=audits))
        info = SchoolYearInfo.objects.filter(school=school, academic_year=year).first()
        overrides = ((info.sheets_override or {}).get(data["semester"]) or {}) if info else {}
        rows_def, keyfn = rows_for(team_id)
        roster = school_roster_counts(school, rows_def, private=is_private_team(team_id))
        teacher_ov = ((info.sheets_override or {}).get("_teachers") or {}) if info else {}
        rows, totals = build_summary(audits, adjustments, overrides, rows_def, keyfn, roster, teacher_ov)
        students_manual = info.students_count if info else None
        from schools.models import Student

        students_db = Student.objects.filter(school=school).count()
        # العدد المُدخل يدويًا (عند الاختلاف) يقدَّم على كشف الطلبة؛ فارغ = كشف الطلبة
        students = students_manual if students_manual is not None else (students_db or None)

    return render(request, "dashboard/school_summary.html", {
        **data,
        "team_id": team_id,
        "page_title": "كشف البيانات الخام للمدرسة",
        "schools": schools,
        "with_forms": len(with_forms),
        "school": school,
        "rows": rows,
        "totals": totals,
        "students": students,
        "students_db": students_db,
        "students_edited": school is not None and students_manual is not None,
        "reason_heads": REASON_HEADS,
        "can_edit": can_edit,
        "secretaries": list(
            __import__("members.models", fromlist=["x"]).TeamMember.objects.filter(team=team_id, role="secretary")
            .order_by("list_order", "id").values_list("name", flat=True)
        ),
        "query": request.GET.urlencode(),
    })
