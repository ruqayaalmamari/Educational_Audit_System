import os
from django.shortcuts import render, redirect

from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.contrib.auth.views import PasswordChangeView
from django.urls import reverse, reverse_lazy



from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from members.models import TeamMember, MemberAccess
from members.access import can_access_team
from dashboard.years import ar_year
from .final_report import can_open_final_report, team_school_type

TEAMS = [
    {
        "id": 1,
        "name": "الفريق الأول",
        "scope": "المدارس الحكومية – ولاية السيب",
    },
    {
        "id": 2,
        "name": "الفريق الثاني",
        "scope": "المدارس الحكومية – بوشر، مسقط، مطرح، قريات والعامرات",
    },
    {
        "id": 3,
        "name": "الفريق الثالث",
        "scope": "المدارس الخاصة – ولاية السيب",
    },
    {
        "id": 4,
        "name": "الفريق الرابع",
        "scope": "المدارس الخاصة – بوشر، مسقط، مطرح، قريات والعامرات",
    },
]


def build_team_summaries(user):
    """
    ملخص كل فريق: رئيس الفريق، المقرر أو المقررون، عدد الفاحصين.
    can_open: هل يستطيع المستخدم الحالي فتح صفحة الفريق.
    """
    from django.db.models import Count

    members = TeamMember.objects.order_by("team", "list_order", "id")

    leaders = {}
    secretaries = {}
    for member in members.filter(role__in=("leader", "secretary")):
        if member.role == "leader":
            leaders.setdefault(member.team, member.name)
        else:
            secretaries.setdefault(member.team, []).append(member.name)

    examiner_counts = dict(
        members.filter(role="examiner")
        .order_by()
        .values_list("team")
        .annotate(total=Count("id"))
    )

    # عدد مدارس كل فريق
    from schools.models import School

    school_counts = dict(
        School.objects.order_by()
        .values_list("team")
        .annotate(total=Count("id"))
    )

    # عدد معلمي مدارس كل فريق الخاضعين للفحص (كما في صفحة «معلمو مدارس الفريق»)
    from schools.models import TeacherRoster

    teacher_counts = dict(
        TeacherRoster.objects.filter(reserve=False, excluded=False).exclude(family="")
        .order_by().values_list("team").annotate(total=Count("id"))
    )

    # عدد الاستمارات المحفوظة لكل فريق (جميع المواد والفصول)
    from forms_library.models import PhysicsAudit

    form_counts = dict(
        PhysicsAudit.objects.order_by()
        .values_list("team")
        .annotate(total=Count("id"))
    )

    # فريق المستخدم الحالي (المشرف العام يفتح جميع الفرق)
    access = None
    user_team = None
    if user.is_authenticated and not user.is_superuser:
        access = MemberAccess.objects.filter(
            user=user
        ).select_related("member").first()
        user_team = access.member.team if access else None

    user_role = ""
    if access is not None and access.member.role != "supervisor":
        user_role = access.member.get_role_display()

    summaries = []
    for team in TEAMS:
        team_id = team["id"]
        summaries.append({
            "id": team_id,
            "name": team["name"],
            "scope": team["scope"],
            "leader": leaders.get(team_id, ""),
            "secretaries": secretaries.get(team_id, []),
            "examiner_count": examiner_counts.get(team_id, 0),
            "school_count": school_counts.get(team_id, 0),
            "teacher_count": teacher_counts.get(team_id, 0),
            "forms_count": form_counts.get(team_id, 0),
            "can_open": (
                user.is_authenticated
                and (
                    user.is_superuser
                    or can_access_team(access, team_id)
                )
            ),
            "is_own_team": user_team is not None and user_team == team_id,
            "user_role": user_role if user_team == team_id else "",
        })

    return summaries


def _visit_ticker(user):
    try:
        from .visit_ticker import visit_ticker

        return visit_ticker(user)
    except Exception:  # noqa: BLE001 — الشريط إضافة لا تُفشل الرئيسية
        return []


def home(request):
    return render(
        request,
        "dashboard/home.html",
        {
            "teams": build_team_summaries(request.user),
            "visit_days": _visit_ticker(request.user),
        },
    )


_DOC_ICONS = [
    ("ضوابط", "⚖️"), ("موجهات", "🧭"), ("صفر", "0️⃣"), ("غير المستكمل", "⏳"),
    ("خط الكتابة", "✍️"), ("الأدلة", "🔎"), ("تكرار", "🔁"),
    ("الفيزياء", "⚛️"), ("الكيمياء", "🧪"), ("الأحياء", "🧬"), ("البيئية", "🌿"),
    ("الرياضيات", "📐"), ("تقنية المعلومات", "💻"), ("الإنجليزية", "🔤"),
    ("اللغة العربية", "📖"), ("الإسلامية", "🕌"), ("هذا وطني", "🏳️"), ("التاريخ", "🏛️"),
    ("الجغرافيا", "🌍"), ("الفنون", "🎨"), ("الموسيقية", "🎵"), ("الرياضة", "⚽"),
]


def _doc_icon(name):
    for key, icon in _DOC_ICONS:
        if key in name:
            return icon
    return "📄"


def _with_icons(items):
    items = list(items)
    for item in items:
        item.icon = _doc_icon(item.name)
    return items


@login_required
def public_library(request):
    """
    المكتبة العامة: الموجهات والضوابط، استمارات الطلبة
    (الصفر وغير المستكمل)، واستمارات الفحص والتدقيق الأصلية.
    """
    from forms_library.models import BlankForm

    forms = BlankForm.objects.order_by("id")

    applied = _with_icons(forms.filter(category="applied"))
    humanities = _with_icons(forms.filter(category="humanities"))

    applied_groups = [
        {
            "label": "المواد باللغة العربية",
            "items": [f for f in applied if "ثنائي اللغة" not in f.name],
        },
        {
            "label": "مواد ثنائي اللغة",
            "items": [f for f in applied if "ثنائي اللغة" in f.name],
        },
    ]

    humanities_groups = [
        {
            "label": "المواد باللغة العربية",
            "items": [f for f in humanities if "الإنجليزية" not in f.name],
        },
        {
            "label": "اللغة الإنجليزية",
            "items": [f for f in humanities if "الإنجليزية" in f.name],
        },
    ]

    return render(
        request,
        "dashboard/library.html",
        {
            "guides": _with_icons(forms.filter(category="library")),
            "student_forms": _with_icons(forms.filter(category="general")),
            "additional_forms": _with_icons(forms.filter(category="additional")),
            "results_forms": _with_icons(forms.filter(category="results")),
            "applied_groups": applied_groups,
            "humanities_groups": humanities_groups,
            "applied_count": len(applied),
            "humanities_count": len(humanities),
        },
    )


def _general_form(keyword):
    """استمارة من «استمارات الطلبة» في المكتبة بكلمة في اسمها."""
    from forms_library.models import BlankForm

    return BlankForm.objects.filter(
        category="general", name__contains=keyword
    ).order_by("id").first()


def _can_approve(user, team_id):
    from .signatures import is_team_leader

    return is_team_leader(user, team_id)


def _can_manage_accounts(user, team_id):
    from .system_admin import can_manage_team_accounts

    return can_manage_team_accounts(user, team_id)


def _pending_accounts(user, team_id):
    """عدد الحسابات المفعّلة / إجمالي أعضاء الفريق (لشارة زر إدارة الحسابات)."""
    if not _can_manage_accounts(user, team_id):
        return ""
    total = TeamMember.objects.filter(team=team_id).count()
    activated = MemberAccess.objects.filter(
        member__team=team_id,
        must_change_password=False,
        user__is_active=True,
    ).count()
    return f"{activated} / {total}" if total else ""


def _pending_approvals(user, team_id):
    if not _can_approve(user, team_id):
        return 0
    try:
        from .approvals import pending_count

        return pending_count(team_id)
    except Exception:
        return 0


def _zero_incomplete_counts(request, team_id):
    """عدد الحاصلين على صفر واستمارات غير المستكمل في العام والفصل الحاليين."""
    try:
        from .models import IncompleteToolsForm, ZeroGradeStudent

        data, year = _zero_period(request, team_id)
        period = {"team": team_id, "academic_year": year, "semester": data["semester"]}
        return {
            "zero": ZeroGradeStudent.objects.filter(**period).count(),
            "incomplete": IncompleteToolsForm.objects.filter(**period).count(),
        }
    except Exception:
        return {"zero": 0, "incomplete": 0}


def _summary_done(request, team_id):
    """ملخصات المدارس المكتملة: مدرسة فُحص جميع معلميها في كشف المعلمين،
    أو (إن لم يكن لها كشف معلمين) لها استمارات في الفصل الحالي."""
    try:
        from forms_library.models import PhysicsAudit
        from schools.models import School
        from schools.roster import coverage_by_school

        data = _grade_report_data(request, team_id)
        with_forms = set(
            PhysicsAudit.objects.filter(id__in=data["audit_ids"]).values_list("school_id", flat=True)
        )
        cov = coverage_by_school(team_id)
        ids = list(School.objects.filter(team=team_id).values_list("id", flat=True))
        done = 0
        for sid in ids:
            c = cov.get(sid)
            if c and c["total"]:
                done += c["done"] >= c["total"]
            elif sid in with_forms:
                done += 1
        return {"done": done, "total": len(ids)}
    except Exception:
        return None


@login_required
def team_detail(request, team_id):
    from django.http import Http404

    team = next(
        (item for item in TEAMS if item["id"] == team_id),
        None
    )

    if team is None:
        raise Http404("الفريق غير موجود")

    if not request.user.is_superuser:
        access = MemberAccess.objects.filter(
            user=request.user
        ).select_related("member").first()

        if access is None:
            raise PermissionDenied("لا توجد صلاحية مرتبطة بحسابك")

        if access.must_change_password:
            raise PermissionDenied(
                "يجب تغيير كلمة المرور قبل استخدام النظام"
            )

        if not can_access_team(access, team_id):
            raise PermissionDenied(
                "لا يمكنك الاطلاع على بيانات فريق آخر"
            )

    members = TeamMember.objects.filter(
        team=team_id
    ).order_by("list_order")

    return render(
        request,
        "dashboard/team_detail.html",
        {
            "team": team,
            "members": members,
            "leader": members.filter(role="leader").first(),
            "secretaries": members.filter(role="secretary"),
            "examiners": members.filter(role="examiner"),
            "can_follow": can_follow_team(request.user, team_id),
            "zero_form": _general_form("صفر"),
            "incomplete_form": _general_form("المستكمل"),
            "zi_counts": _zero_incomplete_counts(request, team_id),
            "summary_done": _summary_done(request, team_id),
            "final_type": team_school_type(team_id),
            "can_final": can_open_final_report(
                request.user, team_school_type(team_id)
            ),
            "can_approve": _can_approve(request.user, team_id),
            "pending_approvals": _pending_approvals(request.user, team_id),
            "can_manage_accounts": _can_manage_accounts(request.user, team_id),
            "returned_count": __import__("dashboard.reviews", fromlist=["x"]).returned_count(request.user, team_id),
            "pending_accounts": _pending_accounts(request.user, team_id),
            "report_status": __import__("dashboard.approval_tasks", fromlist=["x"]).team_report_status(team_id),
            "plan": __import__("dashboard.visit_plan", fromlist=["x"]).plan_summary(team_id),
            "teachers_cov": __import__("schools.roster", fromlist=["x"]).coverage_summary(team_id),
            "students_total": __import__("schools.models", fromlist=["x"]).Student.objects.filter(school__team=team_id, source="file").count(),
            "students_new": __import__("schools.models", fromlist=["x"]).Student.objects.filter(school__team=team_id, source="form").count(),
            # الوميض لتنبيه المقرر فقط، ولغيره يظهر العدد بلا وميض
            "roster_review_blink": MemberAccess.objects.filter(
                user=request.user, member__role="secretary", member__team=team_id
            ).exists() if request.user.is_authenticated and not request.user.is_superuser else False,
            "roster_review": (
                __import__("schools.roster", fromlist=["x"]).review_counts(team_id)
                if __import__("dashboard.visit_plan", fromlist=["x"]).can_edit_plan(request.user, team_id)
                else None
            ),
        }
    )

class MemberPasswordChangeView(PasswordChangeView):
    template_name = "registration/change_password.html"
    success_url = reverse_lazy("password_changed")

    def form_valid(self, form):
        response = super().form_valid(form)

        MemberAccess.objects.filter(
            user=self.request.user
        ).update(must_change_password=False)

        return response

    from django.shortcuts import redirect


def member_home(request):
    if not request.user.is_authenticated:
        return redirect("/login/")

    if request.user.is_superuser:
        return redirect("home")

    access = MemberAccess.objects.filter(
        user=request.user
    ).select_related("member").first()

    if access is None:
        raise PermissionDenied(
            "لم يتم ربط حسابك بأحد الفرق"
        )

    if not access.credentials_delivered:
        return redirect("confirm_credentials")

    if access.must_change_password:
        return redirect("change_password")

    # بعد تسجيل الدخول ينتقل الجميع إلى الصفحة الرئيسية،
    # ورابط «الفريق» في الشريط العلوي يفتح فريق العضو مباشرة
    return redirect("home")

@login_required(login_url="/login/")
def confirm_credentials(request):
    access = MemberAccess.objects.filter(
        user=request.user
    ).select_related("member").first()

    if access is None:
        raise PermissionDenied(
            "لا توجد صلاحية عضو مرتبطة بهذا الحساب"
        )

    if access.credentials_delivered:
        return redirect("member_home")

    if request.method == "POST":
        access.credentials_delivered = True
        access.save()
        return redirect("member_home")

    return render(
        request,
        "registration/confirm_credentials.html"
    )


def can_follow_team(user, team_id):
    """
    صفحة متابعة الفاحصين: للمقرر ورئيس الفريق في فريقهما،
    وللمشرف العام ومدير النظام في جميع الفرق.
    """
    if not user.is_authenticated:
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

    return (
        member.role in ("leader", "secretary")
        and member.team == team_id
    )


@login_required
def team_followup(request, team_id):
    """مؤشرات متابعة الفاحصين في الفريق."""
    from collections import defaultdict
    from django.http import Http404
    from datetime import timedelta
    from django.utils import timezone

    from forms_library.models import PhysicsAudit, PhysicsGradeAdjustment
    from schools.models import School

    team = next(
        (item for item in TEAMS if item["id"] == team_id),
        None
    )
    if team is None:
        raise Http404("الفريق غير موجود")

    if not can_follow_team(request.user, team_id):
        raise PermissionDenied(
            "صفحة المتابعة متاحة لمقرر الفريق ورئيسه والمشرف العام فقط"
        )

    subject_names = dict(PhysicsAudit.SUBJECT_CHOICES)

    members = list(
        TeamMember.objects.filter(team=team_id).order_by("list_order", "id")
    )
    examiners = [m for m in members if m.role == "examiner"]

    # ربط حسابات المستخدمين بأعضاء الفريق
    accesses = {
        access.member_id: access
        for access in MemberAccess.objects.filter(
            member__in=members
        ).select_related("user")
    }
    user_to_member = {
        access.user_id: access.member_id
        for access in accesses.values()
    }

    audits = list(
        PhysicsAudit.objects.filter(
            team=team_id
        ).select_related("school", "examiner").order_by("-updated_at")
    )

    adjustments_by_audit = defaultdict(int)
    for audit_id in PhysicsGradeAdjustment.objects.filter(
        audit__team=team_id
    ).values_list("audit_id", flat=True):
        adjustments_by_audit[audit_id] += 1

    # تجميع المؤشرات لكل فاحص
    stats = defaultdict(lambda: {
        "forms": 0,
        "approved": 0,
        "returned": 0,
        "schools": set(),
        "subjects": set(),
        "adjustments": 0,
        "last_visit": None,
        "last_update": None,
        "match_exact": 0,
        "match_close": 0,
        "match_other": 0,
        "subject_counts": defaultdict(lambda: [0, ""]),
    })
    unlinked_forms = 0

    # مطابقة مادة الاستمارة مع مادة الفاحص
    from .subject_match import match as _subject_match

    spec_by_member = {m.id: m.specialization for m in members}
    name_by_member = {m.id: m.name for m in members}
    mismatch_rows = []

    for audit in audits:
        member_id = user_to_member.get(audit.examiner_id)
        if member_id is None:
            unlinked_forms += 1
            continue

        item = stats[member_id]
        item["forms"] += 1
        if audit.approved_at:
            item["approved"] += 1
        if audit.returned_at:
            item["returned"] += 1
        item["schools"].add(audit.school_id)
        item["subjects"].add(subject_names.get(audit.subject, audit.subject))
        item["adjustments"] += adjustments_by_audit[audit.id]

        state = _subject_match(spec_by_member.get(member_id), audit.subject)
        sc = item["subject_counts"][audit.subject]
        sc[0] += 1
        sc[1] = state
        if state in ("exact", "close", "other"):
            item["match_" + state] += 1
        if state in ("close", "other"):
            mismatch_rows.append({
                "state": state,
                "examiner": name_by_member.get(member_id, ""),
                "examiner_subject": spec_by_member.get(member_id) or "—",
                "form_subject": subject_names.get(audit.subject, audit.subject),
                "teacher": audit.teacher_name,
                "school": audit.school.name if audit.school_id else "",
                "visit_date": audit.visit_date,
                "approved": bool(audit.approved_at),
                "url": reverse("physics_form", args=[team_id]) + f"?subject={audit.subject}&draft={audit.pk}",
            })

        if audit.visit_date and (
            item["last_visit"] is None or audit.visit_date > item["last_visit"]
        ):
            item["last_visit"] = audit.visit_date

        if item["last_update"] is None or audit.updated_at > item["last_update"]:
            item["last_update"] = audit.updated_at

    def member_row(member):
        item = stats[member.id]
        access = accesses.get(member.id)
        return {
            "name": member.name,
            "role": member.get_role_display(),
            "specialization": member.specialization,
            "file_number": member.file_number,
            "account": (
                "مفعّل" if access and access.user.is_active
                else "غير مفعّل" if access
                else "بدون حساب"
            ),
            "account_active": bool(access and access.user.is_active),
            "forms": item["forms"],
            "approved": item["approved"],
            "returned": item["returned"],
            "pending": item["forms"] - item["approved"] - item["returned"],
            "schools": len(item["schools"]),
            "subjects": "، ".join(sorted(item["subjects"])),
            "subject_chips": sorted(
                (
                    {"name": subject_names.get(k, k), "count": v[0], "state": v[1]}
                    for k, v in item["subject_counts"].items()
                ),
                key=lambda x: ({"other": 0, "close": 1, "exact": 2}.get(x["state"], 3), -x["count"]),
            ),
            "match_exact": item["match_exact"],
            "match_close": item["match_close"],
            "match_other": item["match_other"],
            "adjustments": item["adjustments"],
            "last_visit": item["last_visit"],
            "last_update": item["last_update"],
        }

    examiner_rows = [member_row(m) for m in examiners]
    examiner_rows.sort(key=lambda row: (-row["forms"], row["name"]))

    # بقية أعضاء الفريق إن سجّلوا استمارات (الرئيس والمقرر)
    other_rows = [
        member_row(m) for m in members
        if m.role != "examiner" and stats[m.id]["forms"]
    ]

    # المدارس
    team_schools = list(School.objects.filter(team=team_id).order_by("name"))
    school_stats = defaultdict(lambda: {"forms": 0, "last_visit": None})
    for audit in audits:
        entry = school_stats[audit.school_id]
        entry["forms"] += 1
        if audit.visit_date and (
            entry["last_visit"] is None or audit.visit_date > entry["last_visit"]
        ):
            entry["last_visit"] = audit.visit_date

    _tcov = __import__("schools.roster", fromlist=["x"]).coverage_by_school(team_id)
    school_rows = [
        {
            "id": school.id,
            "t_total": _tcov.get(school.id, {}).get("total", 0),
            "t_done": _tcov.get(school.id, {}).get("done", 0),
            "name": school.name,
            "code": school.code,
            "forms": school_stats[school.id]["forms"],
            "last_visit": school_stats[school.id]["last_visit"],
        }
        for school in team_schools
    ]
    school_rows.sort(key=lambda row: (row["forms"] == 0, -row["forms"], row["name"]))

    # المواد
    subject_counts = defaultdict(int)
    subject_approved = defaultdict(int)
    for audit in audits:
        subject_counts[audit.subject] += 1
        if audit.approved_at:
            subject_approved[audit.subject] += 1
    subject_rows = sorted(
        (
            {
                "name": subject_names.get(key, key),
                "forms": count,
                "approved": subject_approved[key],
                "pending": count - subject_approved[key],
            }
            for key, count in subject_counts.items()
        ),
        key=lambda row: -row["forms"],
    )

    today = timezone.localdate()
    week_start = today - timedelta(days=6)

    active_examiners = sum(1 for row in examiner_rows if row["forms"])
    visited_schools = sum(1 for row in school_rows if row["forms"])

    approved_forms = sum(1 for a in audits if a.approved_at)
    returned_forms_count = sum(1 for a in audits if a.returned_at)

    # الاستمارات المُرجعة للفاحصين (للمتابعة)
    member_names = {m.id: m.name for m in members}
    leader_names = dict(MemberAccess.objects.values_list("user_id", "member__name"))
    now_ts = timezone.now()
    returned_rows = sorted(
        (
            {
                "teacher": a.teacher_name,
                "school": a.school.name,
                "subject": subject_names.get(a.subject, a.subject),
                "examiner": member_names.get(user_to_member.get(a.examiner_id), a.examiner.get_username()),
                "returned_at": a.returned_at,
                "days": (now_ts - a.returned_at).days,
                "note": a.return_note,
                "by": leader_names.get(a.returned_by_id, "مدير النظام" if a.returned_by_id else ""),
            }
            for a in audits if a.returned_at
        ),
        key=lambda r: r["returned_at"],
    )
    resubmitted_rows = [
        {
            "teacher": a.teacher_name,
            "school": a.school.name,
            "subject": subject_names.get(a.subject, a.subject),
            "examiner": member_names.get(user_to_member.get(a.examiner_id), a.examiner.get_username()),
            "at": a.resubmitted_at,
        }
        for a in audits
        if a.resubmitted_at and not a.returned_at and not a.approved_at
    ]

    summary = {
        "approved": approved_forms,
        "pending": len(audits) - approved_forms - returned_forms_count,
        "returned": returned_forms_count,
        "approval_rate": (
            round(approved_forms / len(audits) * 100) if audits else 0
        ),
        "examiners": len(examiner_rows),
        "active_examiners": active_examiners,
        "inactive_examiners": len(examiner_rows) - active_examiners,
        "activated_accounts": sum(1 for row in examiner_rows if row["account_active"]),
        "forms": len(audits),
        "forms_today": sum(1 for a in audits if a.visit_date == today),
        "forms_week": sum(
            1 for a in audits
            if a.visit_date and week_start <= a.visit_date <= today
        ),
        "schools_total": len(school_rows),
        "schools_visited": visited_schools,
        "schools_remaining": len(school_rows) - visited_schools,
        "adjustments": sum(adjustments_by_audit.values()),
        "participation": (
            round(active_examiners / len(examiner_rows) * 100)
            if examiner_rows else 0
        ),
        "coverage": (
            round(visited_schools / len(school_rows) * 100)
            if school_rows else 0
        ),
    }

    recent_forms = [
        {
            "teacher": audit.teacher_name,
            "school": audit.school.name,
            "subject": subject_names.get(audit.subject, audit.subject),
            "examiner": (
                next(
                    (m.name for m in members
                     if m.id == user_to_member.get(audit.examiner_id)),
                    audit.examiner.get_username(),
                )
            ),
            "visit_date": audit.visit_date,
            "updated_at": audit.updated_at,
            "approved": bool(audit.approved_at),
            "returned": bool(audit.returned_at),
        }
        for audit in audits[:10]
    ]

    return render(
        request,
        "dashboard/team_followup.html",
        {
            "plan": __import__("dashboard.visit_plan", fromlist=["x"]).plan_summary(team_id),
            "teachers_cov": __import__("schools.roster", fromlist=["x"]).coverage_summary(team_id),
            "mismatch_rows": sorted(mismatch_rows, key=lambda r: ({"other": 0, "close": 1}[r["state"]], r["examiner"])),
            "match_summary": {
                "exact": sum(r["match_exact"] for r in examiner_rows),
                "close": sum(r["match_close"] for r in examiner_rows),
                "other": sum(r["match_other"] for r in examiner_rows),
            },
            "returned_rows": returned_rows,
            "resubmitted_rows": resubmitted_rows,
            "team": team,
            "summary": summary,
            "examiner_rows": examiner_rows,
            "other_rows": other_rows,
            "school_rows": school_rows,
            "subject_rows": subject_rows,
            "recent_forms": recent_forms,
            "unlinked_forms": unlinked_forms,
            "leader": next((m for m in members if m.role == "leader"), None),
            "secretaries": [m for m in members if m.role == "secretary"],
        },
    )


def _bar_rows(pairs, total=None):
    """
    تجهيز صفوف رسم الأعمدة الأفقية: الاسم، القيمة، ونسبة طول العمود.
    pairs: [(الاسم، القيمة)]
    """
    pairs = list(pairs)
    peak = max([value for _label, value in pairs] or [0])
    rows = []
    for label, value in pairs:
        rows.append({
            "label": label,
            "value": value,
            "width": round(value / peak * 100, 1) if peak else 0,
            "share": round(value / total * 100) if total else None,
        })
    return rows


@login_required
def indicators(request):
    """لوحة المؤشرات العامة لجميع الفرق (أرقام مجمّعة دون أسماء)."""
    from collections import Counter, defaultdict
    from datetime import timedelta
    from django.utils import timezone

    from forms_library.models import (
        GradeAdjustmentReason,
        PhysicsAudit,
        PhysicsGradeAdjustment,
    )
    from forms_library.subject_forms import HUMANITIES_SUBJECTS
    from schools.models import School

    subject_names = dict(PhysicsAudit.SUBJECT_CHOICES)
    team_names = {team["id"]: team["name"] for team in TEAMS}

    audits = list(
        PhysicsAudit.objects.values(
            "id", "team", "subject", "school_id",
            "examiner_id", "visit_date", "created_at",
            "approved_at", "returned_at",
        )
    )
    adjustments = list(
        PhysicsGradeAdjustment.objects.values(
            "audit_id", "audit__team", "adjustment_reason", "assessment_tool",
        )
    )

    members = list(TeamMember.objects.values("id", "team", "role"))
    examiner_ids = {m["id"] for m in members if m["role"] == "examiner"}

    accesses = list(
        MemberAccess.objects.values(
            "user_id", "member_id", "member__team", "member__role",
            "user__is_active",
        )
    )
    user_to_member = {a["user_id"]: a["member_id"] for a in accesses}

    schools_by_team = Counter(
        School.objects.values_list("team", flat=True)
    )

    # ---------------- عوامل التصفية (الفريق، المدرسة، الفاحص، المادة) ----------------
    def _int(value):
        value = (value or "").strip()
        return int(value) if value.isdigit() else None

    from .final_report import SCHOOL_TYPES

    sel_type = request.GET.get("type", "").strip()
    if sel_type not in SCHOOL_TYPES:
        sel_type = ""
    type_teams = set(SCHOOL_TYPES[sel_type]["teams"]) if sel_type else set(team_names)

    sel_team = _int(request.GET.get("team"))
    if sel_team not in team_names or sel_team not in type_teams:
        sel_team = None
    sel_school = _int(request.GET.get("school"))
    sel_examiner = _int(request.GET.get("examiner"))
    sel_subject = request.GET.get("subject", "").strip()
    if sel_subject not in subject_names:
        sel_subject = ""

    school_options = list(
        School.objects.values("id", "name", "team").order_by("team", "name")
    )
    member_names = dict(TeamMember.objects.values_list("id", "name"))
    examiner_options = sorted(
        (
            {
                "id": a["user_id"],
                "name": member_names.get(a["member_id"], ""),
                "team": a["member__team"],
            }
            for a in accesses
            if a["member__role"] == "examiner"
        ),
        key=lambda item: (item["team"] or 0, item["name"]),
    )
    subject_options = {
        "applied": [
            {"key": key, "name": name}
            for key, name in PhysicsAudit.SUBJECT_CHOICES
            if key not in HUMANITIES_SUBJECTS
        ],
        "humanities": [
            {"key": key, "name": name}
            for key, name in PhysicsAudit.SUBJECT_CHOICES
            if key in HUMANITIES_SUBJECTS
        ],
    }

    if sel_type:
        audits = [a for a in audits if a["team"] in type_teams]
        schools_by_team = Counter(
            {t: n for t, n in schools_by_team.items() if t in type_teams}
        )
        members = [m for m in members if m["team"] in type_teams]
        accesses = [a for a in accesses if a["member__team"] in type_teams]
    if sel_team:
        audits = [a for a in audits if a["team"] == sel_team]
    if sel_school:
        audits = [a for a in audits if a["school_id"] == sel_school]
        schools_by_team = Counter(
            s["team"] for s in school_options if s["id"] == sel_school
        )
    if sel_examiner:
        audits = [a for a in audits if a["examiner_id"] == sel_examiner]
        member_id = user_to_member.get(sel_examiner)
        members = [m for m in members if m["id"] == member_id]
        accesses = [a for a in accesses if a["user_id"] == sel_examiner]
    if sel_subject:
        audits = [a for a in audits if a["subject"] == sel_subject]

    audit_ids = {a["id"] for a in audits}
    adjustments = [adj for adj in adjustments if adj["audit_id"] in audit_ids]

    filter_labels = []
    if sel_type:
        filter_labels.append(
            "المدارس الحكومية" if sel_type == "government" else "المدارس الخاصة"
        )
    if sel_team:
        filter_labels.append(team_names[sel_team])
    if sel_school:
        filter_labels += [s["name"] for s in school_options if s["id"] == sel_school]
    if sel_examiner:
        filter_labels += [
            e["name"] for e in examiner_options if e["id"] == sel_examiner
        ]
    if sel_subject:
        filter_labels.append(subject_names[sel_subject])

    # ---------------- لكل فريق ----------------
    team_rows = []
    for team in TEAMS:
        if sel_team and team["id"] != sel_team:
            continue
        if team["id"] not in type_teams:
            continue
        tid = team["id"]
        team_audits = [a for a in audits if a["team"] == tid]

        team_examiners = [
            m for m in members
            if m["team"] == tid and m["role"] == "examiner"
        ]
        active_examiners = {
            user_to_member.get(a["examiner_id"])
            for a in team_audits
        } & {m["id"] for m in team_examiners}

        visited = {a["school_id"] for a in team_audits}
        team_adjustments = sum(
            1 for adj in adjustments if adj["audit__team"] == tid
        )
        activated = sum(
            1 for a in accesses
            if a["member__team"] == tid
            and a["member__role"] == "examiner"
            and a["user__is_active"]
        )

        examiners_count = len(team_examiners)
        schools_total = schools_by_team.get(tid, 0)

        team_rows.append({
            "id": tid,
            "name": team["name"],
            "scope": team["scope"],
            "examiners": examiners_count,
            "active_examiners": len(active_examiners),
            "participation": (
                round(len(active_examiners) / examiners_count * 100)
                if examiners_count else 0
            ),
            "activated": activated,
            "forms": len(team_audits),
            "schools_visited": len(visited),
            "schools_total": schools_total,
            "coverage": (
                round(len(visited) / schools_total * 100)
                if schools_total else None
            ),
            "adjustments": team_adjustments,
            "avg_forms": (
                round(len(team_audits) / len(active_examiners), 1)
                if active_examiners else 0
            ),
        })

    # ---------------- الإجماليات ----------------
    today = timezone.localdate()
    week_start = today - timedelta(days=6)

    total_forms = len(audits)
    total_examiners = sum(row["examiners"] for row in team_rows)
    total_active = sum(row["active_examiners"] for row in team_rows)
    total_schools = sum(schools_by_team.values())
    total_visited = len({a["school_id"] for a in audits})

    summary = {
        "forms": total_forms,
        "forms_week": sum(
            1 for a in audits
            if a["visit_date"] and week_start <= a["visit_date"] <= today
        ),
        "examiners": total_examiners,
        "active_examiners": total_active,
        "participation": (
            round(total_active / total_examiners * 100)
            if total_examiners else 0
        ),
        "schools_visited": total_visited,
        "schools_total": total_schools,
        "coverage": (
            round(total_visited / total_schools * 100)
            if total_schools else 0
        ),
        "adjustments": len(adjustments),
        "adjustment_rate": (
            round(len(adjustments) / total_forms, 1) if total_forms else 0
        ),
        "activated": sum(row["activated"] for row in team_rows),
    }

    # ---------------- الرسوم ----------------
    forms_by_team = _bar_rows(
        ((row["name"], row["forms"]) for row in team_rows),
        total=total_forms,
    )
    participation_by_team = [
        {
            "label": row["name"],
            "value": row["participation"],
            "width": row["participation"],
            "note": f'{row["active_examiners"]} من {row["examiners"]}',
        }
        for row in team_rows
    ]

    subject_counts = Counter(a["subject"] for a in audits)
    applied_subjects = _bar_rows(
        sorted(
            (
                (subject_names.get(key, key), count)
                for key, count in subject_counts.items()
                if key not in HUMANITIES_SUBJECTS
            ),
            key=lambda item: -item[1],
        ),
        total=total_forms,
    )
    humanities_subjects = _bar_rows(
        sorted(
            (
                (subject_names.get(key, key), count)
                for key, count in subject_counts.items()
                if key in HUMANITIES_SUBJECTS
            ),
            key=lambda item: -item[1],
        ),
        total=total_forms,
    )

    # الاستمارات خلال آخر 14 يومًا (حسب تاريخ الزيارة)
    days = [today - timedelta(days=offset) for offset in range(13, -1, -1)]
    day_counts = Counter(
        a["visit_date"] for a in audits if a["visit_date"]
    )
    day_peak = max([day_counts.get(day, 0) for day in days] or [0])
    timeline = [
        {
            "label": day.strftime("%m/%d"),
            "full": day.strftime("%Y/%m/%d"),
            "value": day_counts.get(day, 0),
            "height": (
                round(day_counts.get(day, 0) / day_peak * 100, 1)
                if day_peak else 0
            ),
            "is_today": day == today,
        }
        for day in days
    ]

    # أسباب تعديل الدرجات
    reason_names = {
        str(reason.number): reason.description
        for reason in GradeAdjustmentReason.objects.all()
    }
    reason_counts = Counter(adj["adjustment_reason"] for adj in adjustments)
    reasons = _bar_rows(
        sorted(
            (
                (
                    "سبب آخر" if key == "other"
                    else f"{key}. {reason_names.get(str(key), '')}".strip(),
                    count,
                )
                for key, count in reason_counts.items()
            ),
            key=lambda item: -item[1],
        ),
        total=len(adjustments),
    )

    tool_counts = Counter(
        adj["assessment_tool"] for adj in adjustments
        if adj["assessment_tool"]
    )
    tools = _bar_rows(tool_counts.most_common(8), total=len(adjustments))

    # ---------------- رسوم متنوعة (حلقات، دوائر، مساحة، حرارة) ----------------
    from .indicator_charts import PALETTE, area_chart, donut, heat_level, ring, sparkline

    approved_n = sum(1 for a in audits if a["approved_at"])
    returned_n = sum(1 for a in audits if a["returned_at"] and not a["approved_at"])
    pending_n = total_forms - approved_n - returned_n
    approval_rate = round(approved_n / total_forms * 100) if total_forms else 0
    status_donut = donut(
        [("معتمدة", approved_n, "#16a34a"), ("قيد المراجعة", pending_n, "#d97706"), ("مُرجعة", returned_n, "#dc2626")],
        sort=False,
    )
    reasons_donut = donut([(r["label"], r["value"]) for r in reasons], colors=["#991b1b", "#1d4ed8", "#15803d", "#4b5563", "#9ca3af"])
    activated_pct = round(summary["activated"] / summary["examiners"] * 100) if summary["examiners"] else 0
    kpi_rings = {
        "participation": ring(summary["participation"]),
        "coverage": ring(summary["coverage"]),
        "activated": ring(activated_pct),
        "approval": ring(approval_rate),
    }
    team_cards = [
        dict(row, color=PALETTE[i % len(PALETTE)], ring=ring(row["participation"]), cov=ring(row["coverage"] or 0))
        for i, row in enumerate(team_rows)
    ]
    team_columns = [dict(r, color=PALETTE[i % len(PALETTE)]) for i, r in enumerate(forms_by_team)]
    tools_peak = max([r["value"] for r in tools] or [0])
    tool_tiles = [dict(r, level=heat_level(r["value"], tools_peak)) for r in tools]

    from .indicator_charts import GREEN, RED, YELLOW, colored_bars, funnel, gauge, pie

    gauges = {
        "participation": gauge(summary["participation"]),
        "approval": gauge(approval_rate),
        "coverage": gauge(summary["coverage"]),
        "activated": gauge(activated_pct),
    }
    status_pie = pie([("معتمدة", approved_n, GREEN), ("قيد المراجعة", pending_n, YELLOW), ("مُرجعة", returned_n, RED)])
    forms_funnel = funnel([
        ("المسلّمة", total_forms, "#8cc63f"),
        ("تمت مراجعتها", approved_n + returned_n, "#f2705f"),
        ("المعتمدة", approved_n, "#6fb03a"),
    ])
    timeline_dots_avg = (sum(d["value"] for d in timeline) / len(timeline)) if timeline else 0
    line_chart = area_chart(timeline)
    for dot in line_chart["dots"]:
        v = dot["value"]
        dot["color"] = RED if not v else (GREEN if v >= timeline_dots_avg else YELLOW)
    vbars = {
        "teams": colored_bars(forms_by_team),
        "reasons": colored_bars(reasons),
        "applied": colored_bars(applied_subjects),
        "humanities": colored_bars(humanities_subjects),
        "tools": colored_bars(tools),
    }

    # المعلمون لكل فاحص حسب التخصص (لكل فريق)
    from .team_load import compute_load

    load_teams = [t for t in TEAMS if t["id"] in type_teams and (sel_team is None or t["id"] == sel_team)]
    load_data = [(t, compute_load(t["id"], t)) for t in load_teams]
    load_labels = sorted({r["label"] for _t, d in load_data for r in d["rows"] if r["teachers"] or r["examiners"]})
    load_matrix = []
    for label in load_labels:
        cells, n_sum, e_sum = [], 0, 0
        for _t, d in load_data:
            r = next((x for x in d["rows"] if x["label"] == label), None)
            if r is None or not (r["teachers"] or r["examiners"]):
                cells.append(None)
                continue
            n_sum += r["teachers"]; e_sum += r["examiners"]
            cells.append({"n": r["teachers"], "e": r["examiners"], "ratio": r["ratio"], "level": r["level"], "max_day": r["max_day"]})
        load_matrix.append({"label": label, "cells": cells, "n": n_sum, "e": e_sum,
                            "ratio": round(n_sum / e_sum, 1) if e_sum else None})
    load_summary = [{"team": t, "teachers": d["totals"]["teachers"], "examiners": d["totals"]["examiners"],
                     "ratio": d["totals"]["ratio"], "high": d["totals"]["high"], "none": d["totals"]["no_examiner"],
                     "top": max((r for r in d["rows"] if r["ratio"]), key=lambda r: r["ratio"], default=None)}
                    for t, d in load_data]

    return render(
        request,
        "dashboard/indicators.html",
        {
            "gauges": gauges,
            "load_teams": load_teams,
            "load_matrix": load_matrix,
            "load_summary": load_summary,
            "status_pie": status_pie,
            "forms_funnel": forms_funnel,
            "line_chart": line_chart,
            "vbars": vbars,
            "plan_rows": [
                dict(team_name=row["name"], team_id=row["id"], **__import__("dashboard.visit_plan", fromlist=["x"]).plan_summary(row["id"]))
                for row in team_rows
            ],
            "status_donut": status_donut,
            "status_counts": {"approved": approved_n, "pending": pending_n, "returned": returned_n, "rate": approval_rate},
            "reasons_donut": reasons_donut,
            "kpi_rings": kpi_rings,
            "activated_pct": activated_pct,
            "team_cards": team_cards,
            "team_columns": team_columns,
            "tool_tiles": tool_tiles,
            "timeline_chart": area_chart(timeline),
            "spark": sparkline([d["value"] for d in timeline]),
            "summary": summary,
            "team_rows": team_rows,
            "forms_by_team": forms_by_team,
            "participation_by_team": participation_by_team,
            "applied_subjects": applied_subjects,
            "humanities_subjects": humanities_subjects,
            "timeline": timeline,
            "timeline_total": sum(item["value"] for item in timeline),
            "reasons": reasons,
            "tools": tools,
            "updated_at": timezone.localtime(),
            "filters": {
                "type": sel_type,
                "team": sel_team,
                "school": sel_school,
                "examiner": sel_examiner,
                "subject": sel_subject,
            },
            "filter_labels": filter_labels,
            "teams": TEAMS,
            "team_types": {
                tid: key
                for key, info in SCHOOL_TYPES.items()
                for tid in info["teams"]
            },
            "school_options": school_options,
            "examiner_options": examiner_options,
            "subject_options": subject_options,
        },
    )


def _grade_report_data(request, team_id):
    """
    بيانات كشوف تعديل الدرجات لفريق: العام والفصل المختاران،
    وحالات التعديل المستمدة من استمارات الفحص والتدقيق.
    """
    import re
    from collections import Counter
    from django.http import Http404

    from forms_library.models import PhysicsAudit, PhysicsGradeAdjustment
    from forms_library.subject_forms import HUMANITIES_SUBJECTS

    team = next((t for t in TEAMS if t["id"] == team_id), None)
    if team is None:
        raise Http404("الفريق غير موجود")

    from .years import year_key  # 2026/2027م و 2026\2027م و 2026/2027 عام واحد

    audit_years = list(
        PhysicsAudit.objects.filter(team=team_id).values_list(
            "id", "academic_year", "semester"
        )
    )

    # العام الافتراضي: الأكثر استمارات في الفريق
    year_counts = Counter(
        year_key(year) for _id, year, _sem in audit_years if year_key(year)
    )
    years = [
        f"{key}م"
        for key, _count in sorted(
            year_counts.items(), key=lambda item: (-item[1], item[0])
        )
    ] or ["2026/2027م"]

    academic_year = request.GET.get("year") or years[0]
    if academic_year not in years:
        academic_year = years[0]
    selected_year_key = year_key(academic_year)

    semester = request.GET.get("semester")
    if semester not in ("first", "second"):
        semester_counts = Counter(
            sem for _id, year, sem in audit_years
            if year_key(year) == selected_year_key
        )
        semester = (
            semester_counts.most_common(1)[0][0]
            if semester_counts else "first"
        )

    audit_ids = [
        audit_id for audit_id, year, sem in audit_years
        if year_key(year) == selected_year_key and sem == semester
    ]

    adjustments = list(
        PhysicsGradeAdjustment.objects.filter(
            audit_id__in=audit_ids,
        ).select_related("audit", "audit__school").order_by(
            "audit__school__name", "student_name", "id"
        )
    )

    subject_names = dict(PhysicsAudit.SUBJECT_CHOICES)
    counts = Counter(adj.audit.subject for adj in adjustments)

    def fmt(value):
        if value is None:
            return ""
        return format(value, "f").rstrip("0").rstrip(".")

    def build_row(adj):
        if adj.adjustment_reason == "other":
            reason = adj.custom_adjustment_reason or "سبب آخر"
        else:
            reason = adj.adjustment_reason

        return {
            "student": adj.student_name,
            "seat": adj.seat_number,
            "school": adj.audit.school.name,
            "subject": subject_names.get(adj.audit.subject, adj.audit.subject),
            "before": fmt(adj.grade_before),
            "after": fmt(adj.grade_after),
            "reason": reason,
            "tool": adj.assessment_tool,
            "teacher": adj.audit.teacher_name,
            "visit_date": adj.audit.visit_date,
        }

    def subject_rows(key):
        return [
            build_row(adj) for adj in adjustments
            if adj.audit.subject == key
        ]

    subjects = [
        {
            "key": key,
            "name": name,
            "count": counts.get(key, 0),
            "humanities": key in HUMANITIES_SUBJECTS,
        }
        for key, name in PhysicsAudit.SUBJECT_CHOICES
    ]

    leader = TeamMember.objects.filter(
        team=team_id, role="leader"
    ).order_by("list_order", "id").first()

    supervisor = TeamMember.objects.filter(
        role="supervisor"
    ).order_by("id").first()

    return {
        "team": team,
        "years": years,
        "academic_year": academic_year,
        "semester": semester,
        "semester_name": "الثاني" if semester == "second" else "الأول",
        "total": len(adjustments),
        "subjects": subjects,
        "subject_names": subject_names,
        "subject_rows": subject_rows,
        "leader": leader,
        "supervisor": supervisor,
        "adjustments": adjustments,
        "audit_ids": audit_ids,
    }


def _report_query(data):
    from urllib.parse import urlencode

    return urlencode({
        "year": data["academic_year"],
        "semester": data["semester"],
    })


@login_required
def grade_adjustments_report(request, team_id, template="dashboard/grade_report_index.html"):
    """صفحة كشوف النتائج (بطاقات الكشوف)."""
    data = _grade_report_data(request, team_id)

    return render(
        request,
        template,
        {
            **data,
            "query": _report_query(data),
            # حالة اعتماد كشف تعديل الدرجات تظهر على بطاقته في صفحة كشوف النتائج
            "report_status": __import__("dashboard.approval_tasks", fromlist=["x"]).team_report_status(team_id),
            "applied_subjects": [
                s for s in data["subjects"] if not s["humanities"]
            ],
            "humanities_subjects": [
                s for s in data["subjects"] if s["humanities"]
            ],
            "notes_total": _technical_notes_data(
                request, team_id
            )["notes_total"],
            "signoff": __import__("dashboard.report_signoff", fromlist=["x"]).signoff_state(request, data, team_id),
            "subject_groups": [
                {
                    "name": name,
                    "css": css,
                    "subjects": items,
                    "total": sum(item["count"] for item in items),
                }
                for name, css, items in (
                    (
                        "العلوم التطبيقية", "group-applied",
                        [x for x in data["subjects"] if not x["humanities"]],
                    ),
                    (
                        "العلوم الإنسانية", "group-humanities",
                        [x for x in data["subjects"] if x["humanities"]],
                    ),
                )
            ],
        },
    )


@login_required
def grade_adjustments_names(request, team_id):
    """كشف أسماء الطلبة المعدلة درجاتهم: اختيار المادة."""
    return grade_adjustments_report(
        request, team_id, template="dashboard/grade_report_names.html"
    )


@login_required
def grade_adjustments_subject(request, team_id, subject):
    """كشف تعديل الدرجات لمادة واحدة في جدول قابل للبحث والترتيب."""
    from django.http import Http404

    data = _grade_report_data(request, team_id)

    if subject not in data["subject_names"]:
        raise Http404("المادة غير موجودة")

    rows = data["subject_rows"](subject)

    return render(
        request,
        "dashboard/grade_report_subject.html",
        {
            **data,
            "query": _report_query(data),
            "subject": subject,
            "subject_name": data["subject_names"][subject],
            "rows": rows,
            "schools_count": len({row["school"] for row in rows}),
            "students_count": len({(row["seat"], row["student"]) for row in rows}),
        },
    )


@login_required
def grade_adjustments_print(request, team_id, subject):
    """
    تصدير الكشف بالقالب الرسمي (A4 أفقي) للطباعة أو الحفظ PDF.
    subject = all: كشف مستقل لكل مادة فيها حالات.
    """
    from django.http import Http404

    data = _grade_report_data(request, team_id)

    if subject == "all":
        sheets = [
            {"name": s["name"], "rows": data["subject_rows"](s["key"])}
            for s in data["subjects"] if s["count"]
        ]
    elif subject in data["subject_names"]:
        sheets = [{
            "name": data["subject_names"][subject],
            "rows": data["subject_rows"](subject),
        }]
    else:
        raise Http404("المادة غير موجودة")

    return render(
        request,
        "dashboard/grade_adjustments_report.html",
        {
            **data,
            "sheets": sheets,
            "query": _report_query(data),
            "back_subject": subject,
            "sig_images": __import__("dashboard.report_signoff", fromlist=["x"]).signature_images(data, team_id),
        },
    )


# ---------------------------------------------------------------
# كشف بعدد حالات الدرجات المعدلة (جميع مدارس الفريق وجميع المواد)
# ---------------------------------------------------------------

SUMMARY_REASONS = [
    "وجود خطأ في نقل الدرجة من أداة التقويم إلى سجل درجات المعلم",
    "وجود خطأ في رصد الدرجة في البوابة التعليمية",
    "وجود خطأ في التصحيح / التقدير",
    "وجود خطأ في جمع الدرجات في: أداة التقويم أو سجل درجات المعلم",
    "وجود خطأ في جبر درجة المجموع",
    "عدم توفر الدليل على أعمال الطلبة",
]

# صيغ قديمة للأسباب (استمارات الأعوام السابقة) حتى تُحتسب في الكشوف
LEGACY_REASONS = {
    "وجود خطأ في جمع الدرجات في سجل درجات المعلم": 3,
    "وجود خطأ في جمع الدرجات في أداة التقويم أو سجل درجات المعلم": 3,
    "وجود خطأ في التصحيح أو التقدير": 2,
    "وجود خطأ في جبر الدرجة لكل أداة": 4,
    "وجود خطأ في جبر الدرجة": 4,
    "وجود خطأ في جبر درجة المجموع الكلي": 4,
    "عدم وجود عمل للطالب": 5,
}


def _grade_summary_data(request, team_id):
    """
    تجميع حالات تعديل الدرجات لكل مادة حسب سبب التعديل،
    لجميع مدارس الفريق (أو لمدرسة واحدة عند اختيارها).
    """
    from forms_library.models import GradeAdjustmentReason, PhysicsAudit

    data = _grade_report_data(request, team_id)
    adjustments = data["adjustments"]

    # المدارس التي زارها الفريق في الفصل المختار
    schools = sorted(
        {
            (school_id, name)
            for school_id, name in PhysicsAudit.objects.filter(
                id__in=data["audit_ids"]
            ).values_list("school_id", "school__name")
        },
        key=lambda item: item[1] or "",
    )

    school_id = request.GET.get("school") or ""
    school_name = ""
    if school_id:
        match = [s for s in schools if str(s[0]) == school_id]
        if match:
            school_name = match[0][1]
            adjustments = [
                adj for adj in adjustments
                if str(adj.audit.school_id) == school_id
            ]
        else:
            school_id = ""

    # يقبل رقم السبب أو نصه المحفوظ
    reason_lookup = {
        reason.description.strip(): reason.number - 1
        for reason in GradeAdjustmentReason.objects.all()
        if 1 <= reason.number <= 6
    }
    reason_lookup.update(LEGACY_REASONS)
    reason_lookup.update({text: i for i, text in enumerate(SUMMARY_REASONS)})

    def reason_index(adj):
        value = (adj.adjustment_reason or "").strip()
        if value.isdigit() and 1 <= int(value) <= 6:
            return int(value) - 1
        return reason_lookup.get(value)

    per_subject = {}
    for adj in adjustments:
        bucket = per_subject.setdefault(
            adj.audit.subject, {"counts": [0] * 6, "other": 0}
        )
        index = reason_index(adj)
        if index is None:
            bucket["other"] += 1
        else:
            bucket["counts"][index] += 1

    rows = []
    for key, name in PhysicsAudit.SUBJECT_CHOICES:
        if key not in per_subject:
            continue
        bucket = per_subject[key]
        rows.append({
            "key": key,
            "name": name,
            "counts": bucket["counts"],
            "other": bucket["other"],
            "total": sum(bucket["counts"]) + bucket["other"],
        })

    totals = [sum(row["counts"][i] for row in rows) for i in range(6)]
    other_total = sum(row["other"] for row in rows)
    grand_total = sum(totals) + other_total

    def percent(value):
        return round(value * 100 / grand_total) if grand_total else 0

    if school_name:
        title = f"كشف بعدد حالات الدرجات المعدلة – {school_name}"
    else:
        title = f"كشف بعدد حالات الدرجات المعدلة لمدارس {data['team']['name']}"

    subtitle = (
        f"العام الدراسي {ar_year(data['academic_year'])} – "
        f"الفصل الدراسي {data['semester_name']}"
    )

    max_cell = max(
        [c for row in rows for c in row["counts"]]
        + [row["other"] for row in rows] + [1]
    )

    return {
        **data,
        "summary": {
            "title": title,
            "subtitle": subtitle,
            "rows": rows,
            "totals": totals,
            "other_total": other_total,
            "grand_total": grand_total,
            "percents": [percent(v) for v in totals],
            "other_percent": percent(other_total),
            "has_other": other_total > 0,
        },
        "reasons": SUMMARY_REASONS,
        "schools": schools,
        "school_id": school_id,
        "school_name": school_name,
        "schools_count": len({adj.audit.school_id for adj in adjustments}),
        "max_cell": max_cell,
    }


def _summary_query(data):
    from urllib.parse import urlencode

    params = {"year": data["academic_year"], "semester": data["semester"]}
    if data["school_id"]:
        params["school"] = data["school_id"]
    return urlencode(params)


@login_required
def grade_adjustments_summary(request, team_id):
    """عرض الكشف في جدول تفاعلي (مادة × سبب التعديل)."""
    data = _grade_summary_data(request, team_id)
    summary = data["summary"]

    top_reason = None
    reason_totals = list(zip(data["reasons"], summary["totals"]))
    if summary["has_other"]:
        reason_totals.append(("أسباب أخرى", summary["other_total"]))
    if summary["grand_total"]:
        top_reason = max(reason_totals, key=lambda item: item[1])

    def heat(value):
        if not value:
            return 0
        return max(1, round(value * 5 / data["max_cell"]))

    table_rows = [
        {
            **row,
            "cells": [(v, heat(v)) for v in row["counts"]],
            "other_cell": (row["other"], heat(row["other"])),
        }
        for row in summary["rows"]
    ]

    return render(
        request,
        "dashboard/grade_report_summary.html",
        {
            **data,
            "query": _report_query(data),
            "summary_query": _summary_query(data),
            "table_rows": table_rows,
            "footer": list(zip(summary["totals"], summary["percents"])),
            "top_reason": top_reason,
        },
    )


@login_required
def grade_adjustments_summary_export(request, team_id, fmt):
    """تصدير الكشف بقالب Word الرسمي (word) أو PDF (pdf)."""
    import os
    import shutil
    import tempfile
    from urllib.parse import quote

    from django.http import Http404, HttpResponse

    from forms_library.views import convert_word_to_pdf
    from .summary_export import build_summary_document

    if fmt not in ("word", "pdf"):
        raise Http404("صيغة غير مدعومة")

    data = _grade_summary_data(request, team_id)

    folder = tempfile.mkdtemp(prefix="grade_summary_")
    try:
        word_path = os.path.join(folder, "summary.docx")
        build_summary_document(data["summary"], word_path)

        if fmt == "pdf":
            pdf_path = os.path.join(folder, "summary.pdf")
            convert_word_to_pdf(word_path, pdf_path)
            path, ext = pdf_path, "pdf"
            content_type = "application/pdf"
        else:
            path, ext = word_path, "docx"
            content_type = (
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            )

        with open(path, "rb") as handle:
            content = handle.read()
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    target = data["school_name"] or data["team"]["name"]
    filename = (
        f"كشف عدد حالات الدرجات المعدلة - {target} - "
        f"الفصل {data['semester_name']}.{ext}"
    )

    disposition = (
        "inline" if fmt == "pdf" and request.GET.get("inline") else "attachment"
    )
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = (
        f"{disposition}; filename*=UTF-8''{quote(filename)}"
    )
    return response


# ---------------------------------------------------------------
# كشفا الملحوظات الفنية التي تحتاج إلى تطوير
# ---------------------------------------------------------------

def _technical_notes_data(request, team_id):
    """
    الاستمارات التي تتضمن ملحوظات فنية تحتاج إلى تطوير (ملاحظات
    أدوات التقويم)، لجميع مدارس الفريق أو لمدرسة واحدة.
    """
    from forms_library.bilingual import TECHNICAL_OBSERVATIONS_EN
    from forms_library.models import PhysicsAudit
    from forms_library.subject_forms import (
        HUMANITIES_SUBJECTS,
        get_audit_notes,
        get_subject_tools,
    )

    data = _grade_report_data(request, team_id)

    audits = list(
        PhysicsAudit.objects.filter(id__in=data["audit_ids"])
        .select_related("school")
    )

    schools = sorted(
        {(a.school_id, a.school.name) for a in audits},
        key=lambda item: item[1] or "",
    )

    school_id = request.GET.get("school") or ""
    school_name = ""
    match = [s for s in schools if str(s[0]) == school_id]
    if match:
        school_name = match[0][1]
        audits = [a for a in audits if str(a.school_id) == school_id]
    else:
        school_id = ""

    # ملاحظات الاستمارات الإنجليزية تُعرض بالعربية في الكشف
    arabic_of = {en: ar for ar, en in TECHNICAL_OBSERVATIONS_EN.items()}

    def clean_lines(text):
        lines = []
        for line in (text or "").splitlines():
            line = line.strip()
            if line:
                lines.append(arabic_of.get(line, line))
        return lines

    order = {key: i for i, (key, _n) in enumerate(PhysicsAudit.SUBJECT_CHOICES)}
    subject_names = data["subject_names"]
    audits.sort(key=lambda a: (
        order.get(a.subject, 999),
        a.school.name or "",
        a.teacher_name or "",
        a.id,
    ))

    groups = []
    for audit in audits:
        tools = get_subject_tools(audit.subject)
        notes = []
        for tool, text in zip(tools, get_audit_notes(audit)):
            lines = clean_lines(text)
            if lines:
                notes.append({"tool": tool[0], "lines": lines})

        if not notes:
            continue

        if not groups or groups[-1]["key"] != audit.subject:
            groups.append({
                "key": audit.subject,
                "name": subject_names.get(audit.subject, audit.subject),
                "humanities": audit.subject in HUMANITIES_SUBJECTS,
                "rows": [],
            })

        group = groups[-1]
        group["rows"].append({
            "number": len(group["rows"]) + 1,
            "audit_id": audit.id,
            "teacher": (audit.teacher_name or "").strip() or "—",
            "school": audit.school.name,
            "notes": notes,
            "text": [
                f"{n['tool']}: {'، '.join(n['lines'])}" for n in notes
            ],
        })

    # عدد استمارات كل مادة (للنسبة في صفحة العرض)
    totals = {}
    for audit in audits:
        totals[audit.subject] = totals.get(audit.subject, 0) + 1

    for group in groups:
        group["count"] = len(group["rows"])
        group["audits"] = totals.get(group["key"], 0)
        group["percent"] = (
            round(group["count"] * 100 / group["audits"])
            if group["audits"] else 0
        )

    target = school_name or f"مدارس {data['team']['name']}"
    joiner = " – " if school_name else " ل"

    return {
        **data,
        "groups": groups,
        "notes_total": sum(g["count"] for g in groups),
        "audits_total": len(audits),
        "schools": schools,
        "school_id": school_id,
        "school_name": school_name,
        "list_title": (
            "كشف بالاستمارات المتضمنة للملحوظات الفنية التي تحتاج إلى تطوير"
            f"{joiner}{target}"
        ),
        "count_title": (
            "كشف بعدد الاستمارات المتضمنة للملحوظات الفنية التي تحتاج إلى تطوير"
            f"{joiner}{target}"
        ),
        "subtitle": (
            f"العام الدراسي {ar_year(data['academic_year'])} – "
            f"الفصل الدراسي {data['semester_name']}"
        ),
    }


def _word_report_response(request, build, payload, filename, fmt):
    """بناء ملف Word من القالب وإرجاعه Word أو PDF."""
    import os
    import shutil
    import tempfile
    from urllib.parse import quote

    from django.http import Http404, HttpResponse

    from forms_library.views import convert_word_to_pdf

    if fmt not in ("word", "pdf"):
        raise Http404("صيغة غير مدعومة")

    folder = tempfile.mkdtemp(prefix="team_report_")
    try:
        word_path = os.path.join(folder, "report.docx")
        build(payload, word_path)

        if fmt == "pdf":
            pdf_path = os.path.join(folder, "report.pdf")
            convert_word_to_pdf(word_path, pdf_path)
            path, ext = pdf_path, "pdf"
            content_type = "application/pdf"
        else:
            path, ext = word_path, "docx"
            content_type = (
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            )

        with open(path, "rb") as handle:
            content = handle.read()
    finally:
        shutil.rmtree(folder, ignore_errors=True)

    disposition = (
        "inline" if fmt == "pdf" and request.GET.get("inline") else "attachment"
    )
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = (
        f"{disposition}; filename*=UTF-8''{quote(filename + '.' + ext)}"
    )
    return response


@login_required
def technical_notes_list(request, team_id):
    """كشف بالاستمارات المتضمنة للملحوظات الفنية (جدول قابل للبحث)."""
    data = _technical_notes_data(request, team_id)
    return render(
        request,
        "dashboard/technical_notes_list.html",
        {
            **data,
            "query": _report_query(data),
            "summary_query": _summary_query(data),
            "teachers_count": len({
                (row["teacher"], row["school"])
                for g in data["groups"] for row in g["rows"]
            }),
        },
    )


@login_required
def technical_notes_count(request, team_id):
    """كشف بعدد الاستمارات المتضمنة للملحوظات الفنية لكل مادة."""
    data = _technical_notes_data(request, team_id)
    max_count = max([g["count"] for g in data["groups"]] + [1])
    return render(
        request,
        "dashboard/technical_notes_count.html",
        {
            **data,
            "query": _report_query(data),
            "summary_query": _summary_query(data),
            "max_count": max_count,
            "bars": [
                {**g, "width": round(g["count"] * 100 / max_count)}
                for g in data["groups"]
            ],
        },
    )


@login_required
def technical_notes_export(request, team_id, report, fmt):
    """تصدير أحد الكشفين بقالبه الرسمي (Word أو PDF)."""
    from django.http import Http404

    from .notes_export import build_notes_count_document, build_notes_list_document

    data = _technical_notes_data(request, team_id)
    target = data["school_name"] or data["team"]["name"]
    suffix = f" - {target} - الفصل {data['semester_name']}"

    if report == "list":
        return _word_report_response(
            request, build_notes_list_document, data,
            "كشف الاستمارات المتضمنة للملحوظات الفنية" + suffix, fmt,
        )
    if report == "count":
        return _word_report_response(
            request, build_notes_count_document, data,
            "كشف عدد الاستمارات المتضمنة للملحوظات الفنية" + suffix, fmt,
        )
    raise Http404("الكشف غير موجود")


# ---------------------------------------------------------------
# التقرير الختامي لرئيس فريق الفحص والتدقيق النهائي
# ---------------------------------------------------------------

@login_required
def final_report(request, school_type):
    """عرض التقرير الختامي وتعبئة الصعوبات والمقترحات وحفظها."""
    from urllib.parse import urlencode

    from django.contrib import messages
    from django.http import Http404

    from .final_report import (
        SCHOOL_TYPES,
        can_open_final_report,
        final_report_data,
    )
    from .models import FinalReport

    if school_type not in SCHOOL_TYPES:
        raise Http404("التقرير غير موجود")
    if not can_open_final_report(request.user, school_type):
        raise PermissionDenied("التقرير الختامي متاح لرئيس الفريق فقط")

    data = final_report_data(request, school_type)

    if request.method == "POST":
        from django.utils import timezone as _tz

        from .final_report import is_locked, leaders_signed, user_signer_key
        from .signatures import signature_bytes

        query = urlencode({
            "year": data["academic_year"],
            "semester": data["semester"],
        })
        page_url = f"{reverse('final_report', args=[school_type])}?{query}"
        action = request.POST.get("action", "save")
        report = data["report"]
        locked = is_locked(report)

        # ---------------- التوقيع ----------------
        if action in ("sign", "unsign", "reset_signatures"):
            from .audit import log_action

            key = user_signer_key(request.user, school_type)
            if action == "reset_signatures":
                if request.user.is_superuser and report:
                    report.signatures = {}
                    report.save(update_fields=["signatures", "updated_at"])
                    messages.success(request, "تم إلغاء جميع التواقيع وفتح التقرير للتعديل.")
                    log_action("update", target_type="توقيع التقرير الختامي", target_id=report.pk,
                               description="إلغاء جميع التواقيع: " + str(report))
                return redirect(page_url)
            if key is None:
                messages.error(request, "لست من الموقّعين على هذا التقرير.")
                return redirect(page_url)
            if action == "sign":
                if locked:
                    messages.error(request, "التقرير معتمد نهائيًا ومقفل.")
                elif key == "supervisor" and not leaders_signed(school_type, report):
                    messages.error(request, "يوقّع المشرف العام بعد توقيع رئيسي الفريقين.")
                elif signature_bytes(request.user) is None:
                    messages.error(request, "أضف توقيعك أولًا من صفحة «توقيعي» ثم وقّع التقرير.")
                else:
                    if report is None:
                        report = FinalReport.objects.create(
                            school_type=school_type,
                            academic_year=data["academic_year"],
                            semester=data["semester"],
                            difficulties=[],
                            updated_by=request.user,
                        )
                    sigs = dict(report.signatures or {})
                    sigs[key] = {"user_id": request.user.id, "at": _tz.now().isoformat()}
                    report.signatures = sigs
                    report.save(update_fields=["signatures", "updated_at"])
                    if key == "supervisor":
                        messages.success(request, "تم اعتماد التقرير نهائيًا وقفله للتعديل.")
                    else:
                        messages.success(request, "تم توقيع التقرير.")
                    log_action("update", target_type="توقيع التقرير الختامي", target_id=report.pk,
                               description=("اعتماد نهائي: " if key == "supervisor" else "توقيع: ") + str(report))
            else:
                sigs = dict((report.signatures if report else None) or {})
                if key not in sigs:
                    messages.error(request, "لم توقّع على هذا التقرير.")
                elif locked and key != "supervisor":
                    messages.error(request, "التقرير معتمد نهائيًا؛ لا يمكن سحب التوقيع.")
                else:
                    sigs.pop(key)
                    report.signatures = sigs
                    report.save(update_fields=["signatures", "updated_at"])
                    messages.success(request, "تم سحب توقيعك.")
                    log_action("update", target_type="توقيع التقرير الختامي", target_id=report.pk,
                               description="سحب توقيع: " + str(report))
            return redirect(page_url)

        # ---------------- حفظ الصعوبات والمقترحات ----------------
        # مدير النظام يستطيع التعديل حتى بعد القفل (وتُلغى التواقيع عند تغيير المحتوى)
        if locked and not request.user.is_superuser:
            if action == "save":
                messages.error(request, "التقرير معتمد نهائيًا ومقفل للتعديل.")
                return redirect(page_url)
        else:
            items = []
            for difficulty, proposal in zip(
                request.POST.getlist("difficulty"),
                request.POST.getlist("proposal"),
            ):
                difficulty, proposal = difficulty.strip(), proposal.strip()
                if difficulty or proposal:
                    items.append({"difficulty": difficulty, "proposal": proposal})

            defaults = {"difficulties": items, "updated_by": request.user}
            if report and report.signatures and items != list(report.difficulties or []):
                # تعديل المحتوى بعد التوقيع يلغي التواقيع ليُعاد التوقيع
                defaults["signatures"] = {}
                messages.warning(request, "عُدّل محتوى التقرير بعد توقيعه، فأُلغيت التواقيع ويلزم التوقيع من جديد.")

            FinalReport.objects.update_or_create(
                school_type=school_type,
                academic_year=data["academic_year"],
                semester=data["semester"],
                defaults=defaults,
            )

        if action in ("word", "pdf", "print"):
            fmt = "word" if action == "word" else "pdf"
            url = reverse("final_report_export", args=[school_type, fmt])
            return redirect(f"{url}?{query}{'&inline=1' if action == 'print' else ''}")

        if action == "preview":
            return redirect(f"{reverse('final_report', args=[school_type])}?{query}&preview=1")

        messages.success(request, "تم حفظ الصعوبات والمقترحات.")
        return redirect(f"{reverse('final_report', args=[school_type])}?{query}")

    # فريق المستخدم لزر الرجوع
    access = MemberAccess.objects.filter(
        user=request.user
    ).select_related("member").first()
    back_team = (
        access.member.team
        if access and access.member.team in SCHOOL_TYPES[school_type]["teams"]
        else SCHOOL_TYPES[school_type]["teams"][0]
    )

    rows = data["difficulties"] or [{"difficulty": "", "proposal": ""}]
    return render(
        request,
        "dashboard/final_report.html",
        {
            **data,
            "team": {"name": data["school_label"], "scope": data["teams_label"]},
            "back_team": back_team,
            "rows": rows,
            "my_signer_key": __import__("dashboard.final_report", fromlist=["x"]).user_signer_key(request.user, school_type),
            "has_my_signature": __import__("dashboard.signatures", fromlist=["x"]).signature_bytes(request.user) is not None,
            "other_type": next(
                (key, info["label"])
                for key, info in SCHOOL_TYPES.items() if key != school_type
            ),
            "can_open_other": can_open_final_report(
                request.user,
                next(k for k in SCHOOL_TYPES if k != school_type),
            ),
        },
    )


@xframe_options_sameorigin
@login_required
def final_report_export(request, school_type, fmt):
    """تصدير التقرير الختامي بالقالب الرسمي (Word أو PDF)."""
    from django.http import Http404

    from .final_report import SCHOOL_TYPES, can_open_final_report, final_report_data
    from .final_report_export import build_final_report_document

    if school_type not in SCHOOL_TYPES:
        raise Http404("التقرير غير موجود")
    if not can_open_final_report(request.user, school_type):
        raise PermissionDenied("التقرير الختامي متاح لرئيس الفريق فقط")

    data = final_report_data(request, school_type)
    filename = (
        f"التقرير الختامي لرئيس فريق الفحص والتدقيق - {data['school_label']}"
        f" - الفصل {data['semester_name']} {data['academic_year'].replace('/', '-')}"
    )
    return _word_report_response(
        request, build_final_report_document, data, filename, fmt
    )


# ---------------------------------------------------------------
# كشف الطلبة الحاصلين على درجة (صفر) في التقويم المستمر
# ---------------------------------------------------------------

def _require_team_access(request, team_id):
    """عضو الفريق والمشرف العام ومدير النظام."""
    from django.http import Http404

    if not any(t["id"] == team_id for t in TEAMS):
        raise Http404("الفريق غير موجود")
    if request.user.is_superuser:
        return
    access = MemberAccess.objects.filter(
        user=request.user
    ).select_related("member").first()
    if not can_access_team(access, team_id):
        raise PermissionDenied("لا يمكنك الاطلاع على بيانات فريق آخر")


def _zero_period(request, team_id):
    from .final_report import year_key

    data = _grade_report_data(request, team_id)
    return data, year_key(data["academic_year"])


@login_required
def zero_grades(request, team_id):
    """رفع ملف الحاصلين على صفر، والإضافة والتعديل، ثم التصدير."""
    from urllib.parse import urlencode

    from django.contrib import messages

    from schools.models import School

    from .models import ZeroGradeStudent
    from .zero_grades import ImportFileError, extract_students, read_rows

    _require_team_access(request, team_id)
    data, year = _zero_period(request, team_id)
    period = {
        "team": team_id,
        "academic_year": year,
        "semester": data["semester"],
    }
    records = ZeroGradeStudent.objects.filter(**period)

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "import":
            from . import marks_register as mr

            uploaded = request.FILES.get("file")
            default_school = request.POST.get("school_name", "").strip()
            reg_path = None
            if uploaded and (uploaded.name or "").lower().endswith((".xlsx", ".xlsm", ".csv", ".txt")):
                reg_path = mr.save_upload(uploaded)
                if not mr.upload_is_register(reg_path):
                    os.remove(reg_path)
                    reg_path = None
                    uploaded.seek(0)
            if reg_path:
                # سجل درجات البوابة كاملًا: يُستورد في الخلفية ثم يُستخرج منه الحاصلون على صفر
                if mr.import_running():
                    os.remove(reg_path)
                    messages.warning(request, "يجري الآن استيراد سجل درجات آخر؛ انتظر حتى يكتمل ثم أعد المحاولة.")
                else:
                    mr.start_import(reg_path, uploaded.name, year, data["semester"], team_id, request.user)
                    messages.success(request, f"بدأ استيراد سجل الدرجات من «{uploaded.name}». تابع التقدم أعلى الصفحة.")
            elif not uploaded:
                messages.error(request, "اختر ملفًا أولًا.")
            else:
                try:
                    students, stats = extract_students(read_rows(uploaded))
                except ImportFileError as error:
                    messages.error(request, str(error))
                else:
                    existing = {
                        (r.school_name, r.seat_number, r.student_name, r.subject)
                        for r in records
                    }
                    added = duplicates = 0
                    for item in students:
                        item["school_name"] = item["school_name"] or default_school
                        key = (
                            item["school_name"], item["seat_number"],
                            item["student_name"], item["subject"],
                        )
                        if key in existing:
                            duplicates += 1
                            continue
                        existing.add(key)
                        ZeroGradeStudent.objects.create(
                            **period, **item, source="file",
                            created_by=request.user,
                        )
                        added += 1

                    text = f"تم استيراد {added} طالبًا من الملف «{uploaded.name}»."
                    if duplicates:
                        text += f" تُجوهل {duplicates} مكرر موجود مسبقًا."
                    if stats["filtered_by_grade"]:
                        text += f" واستُبعد {stats['skipped']} طالبًا درجتهم ليست صفرًا."
                    if added:
                        messages.success(request, text)
                    else:
                        messages.warning(request, text if students else
                                         "لم أجد في الملف طلبة حاصلين على صفر.")

        elif action == "extract_zeros":
            from .marks_register import extract_zeros

            res = extract_zeros(team_id, year, data["semester"], request.user.pk)
            if res["found"]:
                messages.success(request, f"وُجد في سجل الدرجات {res['found']} حالة درجة صفر في مدارس الفريق؛ أُضيف منها {res['added']} (والباقي موجود مسبقًا).")
            else:
                messages.warning(request, "لا توجد في سجل الدرجات المستورد درجات صفر لمدارس الفريق في هذا الفصل.")

        elif action == "add":
            name = request.POST.get("student_name", "").strip()
            if not name:
                messages.error(request, "اكتب اسم الطالب.")
            else:
                ZeroGradeStudent.objects.create(
                    **period,
                    school_name=request.POST.get("school_name", "").strip(),
                    seat_number=request.POST.get("seat_number", "").strip(),
                    student_name=name,
                    subject=request.POST.get("subject", "").strip(),
                    reason=request.POST.get("reason", "").strip(),
                    created_by=request.user,
                )
                messages.success(request, f"تمت إضافة الطالب «{name}».")

        elif action == "save":
            delete_ids = set(request.POST.getlist("delete"))
            changed = deleted = 0
            for record in records:
                key = str(record.id)
                if key in delete_ids:
                    record.delete()
                    deleted += 1
                    continue
                fields = {}
                for field in ("school_name", "seat_number", "student_name", "subject", "reason"):
                    value = request.POST.get(f"{field}_{key}")
                    if value is not None and value.strip() != getattr(record, field):
                        fields[field] = value.strip()
                if fields.get("student_name", record.student_name):
                    if fields:
                        ZeroGradeStudent.objects.filter(pk=record.pk).update(**fields)
                        changed += 1
            messages.success(
                request, f"تم الحفظ: تعديل {changed}، حذف {deleted}."
            )

        query = urlencode({"year": data["academic_year"], "semester": data["semester"]})
        return redirect(f"{reverse('zero_grades', args=[team_id])}?{query}")

    records = list(records)
    school_names = sorted(
        set(School.objects.filter(team=team_id).values_list("name", flat=True))
        | {r.school_name for r in records if r.school_name}
    )
    record_schools = sorted({r.school_name for r in records})

    return render(
        request,
        "dashboard/zero_grades.html",
        {
            **data,
            "query": _report_query(data),
            "records": records,
            "school_names": school_names,
            "record_schools": record_schools,
            "schools_count": len({r.school_name for r in records}),
            "register": __import__("dashboard.marks_register", fromlist=["x"]).register_summary(team_id),
            "import_status": __import__("dashboard.marks_register", fromlist=["x"]).read_status(),
        },
    )


@login_required
def zero_grades_export(request, team_id, fmt):
    """تصدير الكشف بالقالب الرسمي: صفحة لكل مدرسة (أو مدرسة واحدة)."""
    from .models import ZeroGradeStudent
    from .zero_export import build_zero_grade_document

    _require_team_access(request, team_id)
    data, year = _zero_period(request, team_id)

    records = ZeroGradeStudent.objects.filter(
        team=team_id, academic_year=year, semester=data["semester"],
    )
    school = request.GET.get("school", "")
    if school:
        records = records.filter(school_name=school)

    sheets = {}
    for record in records:
        sheets.setdefault(record.school_name, []).append({
            "seat_number": record.seat_number,
            "student_name": record.student_name,
            "subject": record.subject,
            "reason": record.reason,
        })

    payload = {
        "academic_year": year,
        "sheets": [
            {"school": name, "rows": rows}
            for name, rows in sorted(sheets.items())
        ] or [{"school": school, "rows": []}],
    }
    target = school or data["team"]["name"]
    filename = f"كشف الطلبة الحاصلين على صفر - {target} - الفصل {data['semester_name']}"
    return _word_report_response(
        request, build_zero_grade_document, payload, filename, fmt
    )
