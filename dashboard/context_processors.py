"""متغيرات عامة لجميع القوالب."""

from django.urls import reverse


def my_team(request):
    """
    رابط «الفريق» في شريط القائمة: صفحة فريق العضو مباشرة،
    أو قائمة الفرق في الصفحة الرئيسية للمشرف العام ومن لا فريق له.
    """
    url = "/#teams"
    my_team_id = None
    form_subject = ""
    current_member = None
    user = getattr(request, "user", None)

    if user is not None and user.is_authenticated and not user.is_superuser:
        from members.models import MemberAccess

        access = MemberAccess.objects.filter(
            user=user
        ).select_related("member").first()

        member = access.member if access else None
        if member and member.team and member.role != "supervisor":
            url = reverse("team_detail", kwargs={"team_id": member.team})
            my_team_id = member.team
            # مادة الفاحص الافتراضية لزر «+ استمارة» في القائمة الرئيسية
            try:
                from .subject_match import examiner_subjects

                _fam, _exact = examiner_subjects(member.specialization)
                form_subject = _exact[0] if _exact else ""
            except Exception:
                form_subject = ""

        if member:
            # اسم العضو ووظيفته في الفريق للشريط العلوي
            from .views import TEAMS

            team_name = next(
                (t["name"] for t in TEAMS if t["id"] == member.team), ""
            )
            current_member = {
                "name": member.name,
                "role": member.get_role_display(),
                "team": team_name if member.role != "supervisor" else "",
            }

    elif user is not None and user.is_authenticated and user.is_superuser:
        current_member = {
            "name": user.get_full_name() or user.username,
            "role": "مدير النظام",
            "team": "",
        }

    # تقارير ختامية بانتظار توقيع المستخدم (رئيس فريق أو مشرف عام)
    final_to_sign = []
    if user is not None and user.is_authenticated and not user.is_superuser:
        try:
            from .final_report import pending_signatures_for

            final_to_sign = pending_signatures_for(user)
        except Exception:
            final_to_sign = []

    # منشورات لوحة النقاش غير المقروءة
    forum_unread = {}
    if user is not None and user.is_authenticated:
        try:
            from .forum import notice_counts

            forum_unread = notice_counts(user)
        except Exception:
            forum_unread = {}
        # المشرف العام: لا تظهر شارات التنبيهات والتعاميم بجانب «النقاش»
        if current_member is not None and not user.is_superuser:
            try:
                from members.models import MemberAccess as _MA

                _acc = _MA.objects.select_related("member").filter(user=user).first()
                if _acc and _acc.member.role == "supervisor":
                    forum_unread = {}
            except Exception:
                pass

    forum_notices = []
    if user is not None and user.is_authenticated and request.path == "/":
        try:
            from .forum import latest_notices

            forum_notices = latest_notices(user, 8)
        except Exception:
            forum_notices = []

    mail_unread = 0
    if user is not None and user.is_authenticated:
        try:
            from .mail import unread_mail

            mail_unread = unread_mail(user)
        except Exception:
            mail_unread = 0

    my_summary = None
    if user is not None and user.is_authenticated and request.path == "/":
        try:
            from .my_summary import my_summary as _my_summary

            my_summary = _my_summary(user)
        except Exception:
            my_summary = None

    # تنبيهات الاعتماد (للمشرف العام): التقارير الختامية وكشوف تعديل الدرجات
    approval_alerts = []
    if user is not None and user.is_authenticated and not user.is_superuser:
        try:
            from .report_signoff import pending_signoffs_for

            for item in pending_signoffs_for(user):
                approval_alerts.append({
                    "kind": "grades",
                    "title": f"كشف تعديل الدرجات – {item['team_name']}",
                    "detail": f"{__import__('dashboard.years', fromlist=['x']).ar_year(item['year'])} · الفصل {item['semester_name']} · اعتمده رئيس الفريق",
                    "url": item["url"],
                })
            from django.urls import reverse as _reverse
            from urllib.parse import urlencode

            for item in final_to_sign:
                approval_alerts.append({
                    "kind": "final",
                    "title": f"التقرير الختامي – {item['label']}",
                    "detail": f"{__import__('dashboard.years', fromlist=['x']).ar_year(item['year'])} · الفصل {'الثاني' if item['semester'] == 'second' else 'الأول'}",
                    "url": _reverse("final_report", args=[item["school_type"]]) + "?" + urlencode(
                        {"year": item["year"], "semester": item["semester"]}
                    ),
                })
        except Exception:
            approval_alerts = []

    show_tasks_nav = False
    if user is not None and user.is_authenticated:
        try:
            from .approval_tasks import show_in_nav
            show_tasks_nav = show_in_nav(user)
        except Exception:
            show_tasks_nav = False

    return {
        "show_tasks_nav": show_tasks_nav,
        "approval_alerts": approval_alerts,
        "my_summary": my_summary,
        "mail_unread": mail_unread,
        "forum_unread": forum_unread,
        "forum_notices": forum_notices,
        "final_to_sign": final_to_sign,
        "my_team_url": url,
        "my_team_id": my_team_id,
        "new_form_url": (
            reverse("physics_form", args=[my_team_id]) + (f"?subject={form_subject}" if form_subject else "")
            if my_team_id else ""
        ),
        "current_member": current_member,
    }
