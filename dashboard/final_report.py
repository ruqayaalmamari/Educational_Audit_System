"""
التقرير الختامي لرئيس فريق الفحص والتدقيق النهائي.
تقرير للمدارس الحكومية (الفريقان 1 و 2) وآخر للمدارس الخاصة (3 و 4):
  - الجدول الأول: عدد المعلمين لكل مادة، يُحسب تلقائيًا من استمارات الفحص والتدقيق.
  - الجدول الثاني: الصعوبات والمقترحات، يُعبأ يدويًا ويُحفظ.
"""

import re
from collections import Counter

SCHOOL_TYPES = {
    "government": {
        "label": "المدارس الحكومية",
        "teams": (1, 2),
        "teams_label": "الفريقان الأول والثاني",
    },
    "private": {
        "label": "المدارس الخاصة",
        "teams": (3, 4),
        "teams_label": "الفريقان الثالث والرابع",
    },
}

TOTAL = "__total__"

# أعمدة الجدول الأول كما في القالب: (عنوان المادة، [(العنوان الفرعي، مفاتيح المواد)])
COUNT_BLOCKS = [
    [
        ("التربية الإسلامية", [(None, ["islamic_education"])]),
        ("اللغة العربية", [(None, ["arabic_language"])]),
        ("الرياضيات المتقدمة", [
            ("أحادي", ["advanced_math"]),
            ("ثنائي", ["advanced_math_bilingual"]),
        ]),
        ("الرياضيات الأساسية", [
            ("أحادي", ["basic_math"]),
            ("ثنائي", ["basic_math_bilingual"]),
        ]),
        ("اللغة الإنجليزية", [
            ("أحادي", ["english_core"]),
            ("ثنائي", ["english_bilingual"]),
        ]),
        ("اللغة الإنجليزية مهارات", [(None, ["english_elective"])]),
        ("الدراسات الاجتماعية", [(None, ["social_studies"])]),
        ("الجغرافيا", [(None, ["geography"])]),
        ("العالم من حولي", [(None, ["history"])]),
    ],
    [
        ("الفيزياء", [
            ("أحادي", ["physics"]),
            ("ثنائي", ["physics_bilingual"]),
        ]),
        ("الكيمياء", [
            ("أحادي", ["chemistry"]),
            ("ثنائي", ["chemistry_bilingual"]),
        ]),
        ("الأحياء", [
            ("أحادي", ["biology"]),
            ("ثنائي", ["biology_bilingual"]),
        ]),
        ("الفنون التشكيلية", [(None, ["fine_arts"])]),
        ("الرياضة المدرسية", [(None, ["school_sports"])]),
        ("المهارات الموسيقية", [(None, ["music"])]),
        ("تقنية المعلومات", [(None, ["ict", "ict_bilingual"])]),
        ("العلوم البيئية", [(None, ["environmental_science"])]),
        ("المجموع", [(None, TOTAL)]),
    ],
]

TEAM_ORDINALS = {1: "١", 2: "٢", 3: "٣", 4: "٤"}


def year_key(value):
    """2026/2027م و 2026\\2027م و 2026/2027 عام واحد."""
    from .years import year_key as _key

    return _key(value)


def team_school_type(team_id):
    for key, info in SCHOOL_TYPES.items():
        if team_id in info["teams"]:
            return key
    return None


def can_open_final_report(user, school_type):
    """رئيس الفريق والمقرر لنوع مدارس فريقهما، والمشرف العام ومدير النظام للنوعين."""
    from members.models import MemberAccess

    if not user.is_authenticated or school_type not in SCHOOL_TYPES:
        return False
    if user.is_superuser:
        return True

    access = MemberAccess.objects.filter(
        user=user
    ).select_related("member").first()
    if access is None:
        return False

    member = access.member
    if member.role == "supervisor":
        return True
    # رئيس الفريق والمقرر لنوع مدارس فريقهما (التوقيع لرئيس الفريق فقط)
    return (
        member.role in ("leader", "secretary")
        and member.team in SCHOOL_TYPES[school_type]["teams"]
    )


def build_counts(audits):
    """
    عدد المعلمين لكل مادة = عدد أرقام الملفات المختلفة المعبأة في
    استمارات الفحص والتدقيق (المعلم الذي له أكثر من استمارة يُحسب مرة).
    الاستمارة التي لم يُعبأ فيها رقم الملف تُحسب باسم المعلم ومدرسته.
    """
    digits = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
    teachers = {}
    for audit in audits:
        file_number = re.sub(
            r"\s+", "", (audit.teacher_file_number or "").translate(digits)
        )
        if file_number:
            teacher = ("file", file_number)
        else:
            name = re.sub(r"\s+", " ", (audit.teacher_name or "").strip())
            teacher = (audit.school_id, name) if name else ("audit", audit.id)
        teachers.setdefault(audit.subject, set()).add(teacher)

    per_subject = {key: len(value) for key, value in teachers.items()}
    total = sum(per_subject.values())

    blocks = []
    for block in COUNT_BLOCKS:
        groups = []
        for title, parts in block:
            cells = []
            for sub_title, keys in parts:
                if keys == TOTAL:
                    value = total
                else:
                    value = sum(per_subject.get(k, 0) for k in keys)
                cells.append({"sub": sub_title, "value": value})
            groups.append({
                "title": title,
                "cells": cells,
                "split": len(cells) > 1,
            })
        blocks.append(groups)

    return blocks, total


def final_report_data(request, school_type):
    """بيانات التقرير لنوع المدارس والعام والفصل المختارين."""
    from dashboard.models import FinalReport
    from forms_library.models import PhysicsAudit
    from members.models import TeamMember

    info = SCHOOL_TYPES[school_type]

    rows = list(
        PhysicsAudit.objects.filter(team__in=info["teams"]).values_list(
            "academic_year", "semester"
        )
    )
    year_counts = Counter(year_key(y) for y, _s in rows if year_key(y))
    years = [
        key for key, _n in sorted(
            year_counts.items(), key=lambda item: (-item[1], item[0])
        )
    ] or ["2026/2027"]

    selected_year = year_key(request.GET.get("year") or request.POST.get("year"))
    if selected_year not in years:
        selected_year = years[0]

    semester = request.GET.get("semester") or request.POST.get("semester")
    if semester not in ("first", "second"):
        semester_counts = Counter(
            s for y, s in rows if year_key(y) == selected_year
        )
        semester = (
            semester_counts.most_common(1)[0][0]
            if semester_counts else "first"
        )

    audits = [
        audit for audit in PhysicsAudit.objects.filter(
            team__in=info["teams"], semester=semester
        )
        if year_key(audit.academic_year) == selected_year
    ]
    blocks, total = build_counts(audits)

    report = FinalReport.objects.filter(
        school_type=school_type,
        academic_year=selected_year,
        semester=semester,
    ).select_related("updated_by").first()

    difficulties = list(report.difficulties) if report else []

    leaders = []
    for team_id in info["teams"]:
        leader = TeamMember.objects.filter(
            team=team_id, role="leader"
        ).order_by("list_order", "id").first()
        leaders.append({
            "team": team_id,
            "number": TEAM_ORDINALS.get(team_id, str(team_id)),
            "name": leader.name if leader else "",
        })

    supervisor = TeamMember.objects.filter(
        role="supervisor"
    ).order_by("list_order", "id").first()

    first, _sep, second = selected_year.partition("/")

    return {
        "school_type": school_type,
        "school_label": info["label"],
        "teams_label": info["teams_label"],
        "years": years,
        "academic_year": selected_year,
        "year_display": __import__("dashboard.years", fromlist=["x"]).ar_year(selected_year, suffix=False),
        "semester": semester,
        "semester_name": "الثاني" if semester == "second" else "الأول",
        "blocks": blocks,
        "total": total,
        "audits_count": len(audits),
        "difficulties": difficulties,
        "report": report,
        "signers": report_signers(school_type, report),
        "locked": is_locked(report),
        "leaders_signed": leaders_signed(school_type, report),
        "leaders": leaders,
        "supervisor": supervisor.name if supervisor else "",
    }


# ------------------------------------------------------------------
# تواقيع التقرير الختامي: رئيسا الفريقين أولًا ثم المشرف العام (اعتماد نهائي)
# ------------------------------------------------------------------
def _parse_time(value):
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime

    dt = parse_datetime(value or "")
    if dt is None:
        return None
    return timezone.localtime(dt) if timezone.is_aware(dt) else dt


def report_signers(school_type, report):
    """الموقّعون الثلاثة وحالة توقيع كل منهم."""
    from members.models import MemberAccess, TeamMember

    info = SCHOOL_TYPES[school_type]
    sigs = (getattr(report, "signatures", None) or {}) if report else {}
    rows = []

    def add(key, label, member):
        access = (
            MemberAccess.objects.select_related("user").filter(member=member).first()
            if member else None
        )
        entry = sigs.get(key) or {}
        rows.append({
            "key": key,
            "label": label,
            "name": member.name if member else "",
            "user": access.user if access else None,
            "signed": bool(entry),
            "signed_at": _parse_time(entry.get("at")),
            "is_supervisor": key == "supervisor",
        })

    for team_id in info["teams"]:
        leader = TeamMember.objects.filter(
            team=team_id, role="leader"
        ).order_by("list_order", "id").first()
        add(f"leader_{team_id}", f"رئيس الفريق {TEAM_ORDINALS.get(team_id, team_id)}", leader)

    supervisor = TeamMember.objects.filter(role="supervisor").order_by("list_order", "id").first()
    add("supervisor", "المشرف العام على أعمال الفحص والتدقيق", supervisor)
    return rows


def user_signer_key(user, school_type):
    """خانة التوقيع الخاصة بالمستخدم في هذا التقرير (إن وُجدت)."""
    from members.models import MemberAccess

    if not user.is_authenticated or school_type not in SCHOOL_TYPES:
        return None
    access = MemberAccess.objects.select_related("member").filter(user=user).first()
    if access is None:
        return None
    member = access.member
    if member.role == "supervisor":
        return "supervisor"
    if member.role == "leader" and member.team in SCHOOL_TYPES[school_type]["teams"]:
        return f"leader_{member.team}"
    return None


def is_locked(report):
    return bool(report and (getattr(report, "signatures", None) or {}).get("supervisor"))


def leaders_signed(school_type, report):
    sigs = (getattr(report, "signatures", None) or {}) if report else {}
    return all(f"leader_{t}" in sigs for t in SCHOOL_TYPES[school_type]["teams"])


def pending_signatures_for(user):
    """تقارير ختامية بانتظار توقيع هذا المستخدم (للتنبيه في الشريط العلوي)."""
    from dashboard.models import FinalReport

    result = []
    for school_type in SCHOOL_TYPES:
        key = user_signer_key(user, school_type)
        if not key:
            continue
        for report in FinalReport.objects.filter(school_type=school_type):
            sigs = report.signatures or {}
            if key in sigs or "supervisor" in sigs:
                continue
            if key == "supervisor":
                if not leaders_signed(school_type, report):
                    continue
            elif not sigs:
                # لا ننبه الرئيس إلا بعد أن يبدأ أحد التوقيع
                continue
            result.append({
                "school_type": school_type,
                "year": report.academic_year,
                "semester": report.semester,
                "label": SCHOOL_TYPES[school_type]["label"],
            })
    return result
