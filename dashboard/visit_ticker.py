"""الشريط المتحرك في الرئيسية: مدارس اليوم ومدارس يوم الزيارة التالي من خطة الزيارات."""

from collections import Counter
from datetime import timedelta

from django.db.models import Count
from django.urls import reverse
from django.utils import timezone

from .visit_plan import WEEKDAYS, can_view_plan

TEAM_SHORT = {1: "الفريق 1", 2: "الفريق 2", 3: "الفريق 3", 4: "الفريق 4"}


def _day_label(day, today):
    if day == today:
        return "اليوم"
    if day == today + timedelta(days=1):
        return "غدًا"
    return f"{WEEKDAYS[day.weekday()]} {day:%m/%d}"


def visit_ticker(user):
    """
    مدارس اليوم ومدارس الغد فقط من خطة الزيارات.
    مجموعات الشريط: [{label, date, items:[{team, school, teachers, location, forms, url}]}]
    يرى كل عضو مدارس فريقه، والمشرف العام ومدير النظام مدارس كل الفرق.
    """
    if not user.is_authenticated:
        return []
    from forms_library.models import PhysicsAudit
    from schools.models import SchoolVisit, TeacherRoster

    teams = [t for t in (1, 2, 3, 4) if can_view_plan(user, t)]
    if not teams:
        return []
    today = timezone.localdate()
    visits = SchoolVisit.objects.filter(team__in=teams, visit_date__gte=today)
    # اليوم والغد فقط
    days = [today, today + timedelta(days=1)]
    rows = list(
        visits.filter(visit_date__in=days).select_related("school")
        .order_by("visit_date", "team", "order", "id")
    )
    if not rows:
        return []  # لا زيارات اليوم ولا غدًا: لا يظهر الشريط
    ids = [v.school_id for v in rows]
    teachers = dict(
        TeacherRoster.objects.filter(school_id__in=ids, reserve=False, excluded=False)
        .exclude(family="").order_by().values_list("school_id").annotate(n=Count("id"))
    )
    forms = Counter(
        PhysicsAudit.objects.filter(school_id__in=ids, is_completed=False)
        .values_list("school_id", flat=True)
    )
    groups = []
    for day in days:
        items = [
            {
                "team": TEAM_SHORT.get(v.team, ""),
                "school": v.school.name,
                "teachers": teachers.get(v.school_id, 0),
                "location": v.location,
                "forms": forms.get(v.school_id, 0),
                "url": reverse("visit_plan", args=[v.team]),
            }
            for v in rows if v.visit_date == day
        ]
        groups.append({
            "label": _day_label(day, today),
            "is_today": day == today,
            "date": day,
            "teachers": sum(i["teachers"] for i in items),
            "items": items,
        })
    return groups
