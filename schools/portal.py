"""
بوابة المدارس (صفحات عامة بلا تسجيل دخول):

1) بيانات ممثلي المدرسة ومعلمي الصف الثاني عشر
   - تختار المدرسة اسمها، فتظهر بياناتها الحالية لتعديلها.
   - عند الحفظ: يُستبدل ممثلو المدرسة، ويدخل كشف المعلمين مباشرة إلى كشف الفريق
     مع مقارنته ببيانات القاعدة (SQL) بالطريقة نفسها المستخدمة في كشوف المدارس.
2) حجز موعد الفحص بالأسبقية
   - يحدد مدير النظام الفترة وأيام العمل وأقصى عدد مدارس ومعلمين في اليوم لكل فريق.
   - الحجز يكتب موعد المدرسة مباشرة في خطة زيارات فريقها.

لا تظهر في هاتين الصفحتين أي روابط لبقية النظام.
"""

import datetime
import io
import json
import re

from django.contrib import messages
from django.core.management.base import OutputWrapper
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from .models import BookingWindow, School, SchoolDataSubmission, SchoolRepresentative, SchoolVisit, TeacherRoster
from .roster import FAMILY_LABELS, family_for_subject

WEEKDAY_NAMES = {6: "الأحد", 0: "الاثنين", 1: "الثلاثاء", 2: "الأربعاء", 3: "الخميس", 4: "الجمعة", 5: "السبت"}
MAX_TEACHERS = 120
MAX_REPS = 8


# ---------------------------------------------------------------- أدوات مشتركة
def _schools():
    return list(School.objects.order_by("name").values("id", "name", "code", "team"))


def _school_from(request):
    sid = request.POST.get("school") or request.GET.get("school") or ""
    if not str(sid).isdigit():
        return None
    return School.objects.filter(pk=int(sid)).first()


def _clean(v, n):
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def _digits(v):
    v = str(v or "").strip().translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    if v.endswith(".0"):
        v = v[:-2]
    return re.sub(r"\s+", "", v)


def _active_rows(school):
    """معلمو المدرسة كما في كشف الفريق (دون المحفوظين احتياطًا للاستمارات)."""
    return TeacherRoster.objects.filter(school=school, reserve=False).order_by("subject", "name")


def teacher_count(school):
    return _active_rows(school).filter(excluded=False).count()


def subject_options():
    """المواد التي لها استمارة فحص، كما تُكتب في الكشوف."""
    names = set(FAMILY_LABELS.values())
    for s in TeacherRoster.objects.values_list("subject", flat=True).distinct():
        s = (s or "").strip()
        if s and family_for_subject(s):
            names.add(s)
    return sorted(n for n in names if family_for_subject(n))


def _portal_ctx(**kw):
    base = {"schools": _schools(), "window": BookingWindow.current()}
    base.update(kw)
    return base


# ---------------------------------------------------------------- الصفحة الرئيسية
def portal_home(request):
    return render(request, "dashboard/school_portal/home.html", _portal_ctx(active="home"))


# ---------------------------------------------------------------- 1) بيانات المعلمين والممثلين
def _reconcile(school, rows):
    """يُدخل كشف المدرسة إلى كشف الفريق ويقارنه ببيانات القاعدة. يعيد ملخصًا نصيًا."""
    from schools.management.commands.import_teacher_roster import Command

    cmd = Command()
    out = io.StringIO()
    cmd.stdout = OutputWrapper(out)
    cmd.stderr = OutputWrapper(io.StringIO())
    items = [(r, r["family"]) for r in rows]
    cmd._import_school_lists({school: items})
    # أسماء الشعب (لا يكتبها أمر الاستيراد)
    for r in rows:
        TeacherRoster.objects.filter(school=school, file_number=r["file_number"], family=r["family"]).update(
            section_names=r["section_names"]
        )
    lines = [l.strip() for l in out.getvalue().splitlines() if l.strip().startswith("الفريق")]
    return lines[0] if lines else ""


def portal_data(request):
    school = _school_from(request)
    ctx = _portal_ctx(school=school, subjects=subject_options(), active="data")
    if not school:
        return render(request, "dashboard/school_portal/data.html", ctx)

    if request.method == "POST":
        by_name = _clean(request.POST.get("by_name"), 200)
        by_phone = _digits(request.POST.get("by_phone"))[:30]
        errors = []
        if not by_name or not by_phone:
            errors.append("اكتب اسم من يُدخل البيانات ورقم هاتفه.")

        reps = []
        for i in range(MAX_REPS):
            name = _clean(request.POST.get(f"rep_name_{i}"), 200)
            if not name:
                continue
            reps.append(dict(name=name, job_title=_clean(request.POST.get(f"rep_job_{i}"), 150),
                             phone=_digits(request.POST.get(f"rep_phone_{i}"))[:30]))

        rows, seen, raw = [], set(), []
        for i in range(MAX_TEACHERS):
            name = _clean(request.POST.get(f"t_name_{i}"), 200)
            fn = _digits(request.POST.get(f"t_file_{i}"))[:30]
            subj = _clean(request.POST.get(f"t_subject_{i}"), 100)
            if not (name or fn):
                continue
            raw.append(dict(file_number=fn, name=name, subject=subj,
                            specialization=_clean(request.POST.get(f"t_spec_{i}"), 100),
                            appointment_year=_digits(request.POST.get(f"t_year_{i}"))[:10],
                            section_names=_clean(request.POST.get(f"t_sections_{i}"), 200),
                            sections=_digits(request.POST.get(f"t_count_{i}"))))
            if not name or not fn or not subj:
                errors.append(f"السطر {i + 1}: اكتب الاسم والرقم الوظيفي/المدني والمادة.")
                continue
            fam = family_for_subject(subj)
            if not fam:
                errors.append(f"السطر {i + 1}: المادة «{subj}» ليست ضمن مواد الفحص.")
                continue
            if (fn, fam) in seen:
                continue
            seen.add((fn, fam))
            names = _clean(request.POST.get(f"t_sections_{i}"), 200)
            count = _digits(request.POST.get(f"t_count_{i}"))
            count = int(count) if count.isdigit() else len([x for x in re.split(r"[،,\s]+", names) if x])
            year = _digits(request.POST.get(f"t_year_{i}"))[:10]
            rows.append(dict(file_number=fn, name=name, subject=subj, family=fam, sections=min(count, 99),
                             section_names=names, appointment_year=year,
                             specialization=_clean(request.POST.get(f"t_spec_{i}"), 100)))
        if not rows:
            errors.append("أضف معلمًا واحدًا على الأقل.")

        if errors:
            ctx.update(errors=errors[:8], posted=True, by_name=by_name, by_phone=by_phone,
                       reps=reps or [{}], teachers=raw or [{}])
            return render(request, "dashboard/school_portal/data.html", ctx)

        with transaction.atomic():
            SchoolRepresentative.objects.filter(school=school).delete()
            for n, r in enumerate(reps, 1):
                SchoolRepresentative.objects.create(school=school, order=n, **r)
            summary = _reconcile(school, rows)
            SchoolDataSubmission.objects.create(school=school, by_name=by_name, by_phone=by_phone,
                                                teachers=len(rows), reps=len(reps), summary=summary[:300])
        try:
            from dashboard.audit import log_action
            log_action("update", target_type="بوابة المدارس", target_id=school.pk, team=school.team,
                       username=f"{by_name} (بوابة المدارس)"[:150],
                       description=f"بيانات {school.name}: {len(rows)} معلمًا، {len(reps)} ممثلًا. هاتف المُدخِل {by_phone}")
        except Exception:  # noqa: BLE001
            pass
        messages.success(request, f"تم حفظ بيانات {school.name}: {len(rows)} معلمًا و{len(reps)} ممثلًا، ووصلت إلى فريق الفحص.")
        return redirect(reverse("school_portal_data") + f"?school={school.pk}&saved=1")

    last = school.portal_submissions.first()
    teachers = [dict(file_number=t.file_number, name=t.name, subject=t.subject, specialization=t.specialization,
                     appointment_year=t.appointment_year, sections=t.sections or "", section_names=t.section_names)
                for t in _active_rows(school)]
    reps = [dict(name=r.name, job_title=r.job_title, phone=r.phone) for r in school.representatives.all()]
    ctx.update(teachers=teachers or [{}], reps=reps or [{}], last=last,
               by_name=last.by_name if last else "", by_phone=last.by_phone if last else "",
               saved=request.GET.get("saved") == "1")
    return render(request, "dashboard/school_portal/data.html", ctx)


# ---------------------------------------------------------------- 2) حجز المواعيد
def _days(win):
    if not (win.start_date and win.end_date):
        return []
    closed = win.closed_set()
    wd = set(win.weekdays or [])
    d, out = win.start_date, []
    while d <= win.end_date and len(out) < 200:
        if d.weekday() in wd and d not in closed:
            out.append(d)
        d += datetime.timedelta(days=1)
    return out


def day_load(team, days):
    """لكل يوم: المدارس المحجوزة وعدد معلميها لفريق معيّن."""
    visits = SchoolVisit.objects.filter(team=team, visit_date__in=days).select_related("school")
    counts = dict(
        TeacherRoster.objects.filter(school__in=[v.school_id for v in visits], reserve=False, excluded=False)
        .values_list("school").annotate(n=Count("id"))
    )
    load = {d: {"schools": [], "teachers": 0} for d in days}
    for v in visits:
        n = counts.get(v.school_id, 0)
        load[v.visit_date]["schools"].append((v.school, n))
        load[v.visit_date]["teachers"] += n
    return load


def booking_state(win, today=None):
    today = today or timezone.localdate()
    if not win.is_open:
        return "closed", "الحجز غير متاح حاليًا."
    if not (win.start_date and win.end_date) or not win.weekdays:
        return "closed", "لم تُحدَّد فترة الفحص بعد."
    if win.end_date <= today:
        return "closed", "انتهت فترة الحجز."
    return "open", ""


def portal_booking(request):
    win = BookingWindow.current()
    school = _school_from(request)
    state, state_msg = booking_state(win)
    ctx = _portal_ctx(school=school, state=state, state_msg=state_msg, active="booking",
                      weekday_names="، ".join(WEEKDAY_NAMES[d] for d in [6, 0, 1, 2, 3, 4, 5] if d in (win.weekdays or [])))
    if not school:
        return render(request, "dashboard/school_portal/booking.html", ctx)

    today = timezone.localdate()
    days = _days(win)
    my_n = teacher_count(school)
    visit = SchoolVisit.objects.filter(school=school).first()
    current = visit.visit_date if (visit and visit.visit_date in days) else None

    if request.method == "POST" and state == "open":
        by_name = _clean(request.POST.get("by_name"), 200)
        by_phone = _digits(request.POST.get("by_phone"))[:30]
        try:
            day = datetime.date.fromisoformat(request.POST.get("day", ""))
        except ValueError:
            day = None
        error = ""
        if not by_name or not by_phone:
            error = "اكتب اسم من يحجز ورقم هاتفه."
        elif my_n == 0:
            error = "أدخل بيانات معلمي الصف الثاني عشر أولًا من صفحة «بيانات المعلمين والممثلين»."
        elif day not in days or day <= today:
            error = "اختر يومًا متاحًا من الأيام المعروضة."
        if not error:
            with transaction.atomic():
                load = day_load(school.team, [day])[day]
                others = [(s, n) for s, n in load["schools"] if s.pk != school.pk]
                used_t = sum(n for _, n in others)
                if len(others) >= win.max_schools:
                    error = "اكتمل عدد المدارس في هذا اليوم. اختر يومًا آخر."
                elif used_t + my_n > win.max_teachers:
                    error = (f"لا يتسع هذا اليوم لعدد معلمي مدرستكم ({my_n}): "
                             f"المتبقي {max(win.max_teachers - used_t, 0)} معلمًا فقط. اختر يومًا آخر.")
                else:
                    v, _ = SchoolVisit.objects.update_or_create(
                        school=school,
                        defaults=dict(team=school.team, visit_date=day, booked_at=timezone.now(),
                                      booked_by=by_name, booked_phone=by_phone),
                    )
        if error:
            messages.error(request, error)
        else:
            try:
                from dashboard.audit import log_action
                log_action("update", target_type="حجز موعد فحص", target_id=school.pk, team=school.team,
                           username=f"{by_name} (بوابة المدارس)"[:150],
                           description=f"{school.name} حجزت يوم {day:%Y-%m-%d}. هاتف {by_phone}")
            except Exception:  # noqa: BLE001
                pass
            messages.success(request, f"تم حجز موعد الفحص لمدرسة {school.name} يوم {WEEKDAY_NAMES[day.weekday()]} {day:%d/%m/%Y}.")
        return redirect(reverse("school_portal_booking") + f"?school={school.pk}")

    load = day_load(school.team, days)
    cells = []
    for d in days:
        l = load[d]
        others = [s for s, _ in l["schools"] if s.pk != school.pk]
        used_t = sum(n for s, n in l["schools"] if s.pk != school.pk)
        left_s = win.max_schools - len(others)
        left_t = win.max_teachers - used_t
        mine = (d == current)
        if mine:
            status = "mine"
        elif d <= today:
            status = "past"
        elif left_s <= 0:
            status = "full"
        elif left_t < my_n:
            status = "small"
        else:
            status = "free"
        cells.append(dict(day=d, name=WEEKDAY_NAMES[d.weekday()], status=status,
                          left_s=max(left_s, 0), left_t=max(left_t, 0)))
    weeks = []
    for c in cells:
        key = c["day"] - datetime.timedelta(days=(c["day"].weekday() + 1) % 7)  # بداية الأسبوع (الأحد)
        if not weeks or weeks[-1]["start"] != key:
            weeks.append({"start": key, "cells": []})
        weeks[-1]["cells"].append(c)
    ctx.update(weeks=weeks, current=current, my_n=my_n,
               current_name=WEEKDAY_NAMES[current.weekday()] if current else "",
               old_visit=visit.visit_date if (visit and not current) else None,
               by_name=(visit.booked_by if visit else "") or (school.portal_submissions.first().by_name if school.portal_submissions.exists() else ""),
               by_phone=(visit.booked_phone if visit else "") or (school.portal_submissions.first().by_phone if school.portal_submissions.exists() else ""))
    return render(request, "dashboard/school_portal/booking.html", ctx)


# ---------------------------------------------------------------- إعدادات مدير النظام
def portal_admin(request):
    from django.core.exceptions import PermissionDenied

    if not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not request.user.is_superuser:
        raise PermissionDenied("هذه الصفحة متاحة لمدير النظام فقط")
    win = BookingWindow.current()
    if request.method == "POST":
        def _date(k):
            try:
                return datetime.date.fromisoformat(request.POST.get(k, ""))
            except ValueError:
                return None
        win.start_date, win.end_date = _date("start_date"), _date("end_date")
        win.weekdays = sorted({int(x) for x in request.POST.getlist("weekdays") if x.isdigit() and int(x) in WEEKDAY_NAMES})
        win.closed_dates = request.POST.get("closed_dates", "")[:2000]
        for k in ("max_schools", "max_teachers"):
            v = _digits(request.POST.get(k))
            if v.isdigit() and 0 < int(v) < 1000:
                setattr(win, k, int(v))
        win.note = _clean(request.POST.get("note"), 300)
        win.is_open = request.POST.get("is_open") == "1"
        if win.start_date and win.end_date and win.end_date < win.start_date:
            messages.error(request, "تاريخ النهاية قبل تاريخ البداية.")
        else:
            win.save()
            try:
                from dashboard.audit import log_action
                log_action("update", target_type="فترة حجز المواعيد",
                           description=f"{win.start_date} → {win.end_date} · {win.max_schools} مدارس · {win.max_teachers} معلمًا · {'مفتوح' if win.is_open else 'مغلق'}")
            except Exception:  # noqa: BLE001
                pass
            messages.success(request, "تم حفظ إعدادات الحجز.")
        return redirect("school_portal_admin")

    days = _days(win)
    teams = []
    for t, tname in School.TEAM_CHOICES:
        load = day_load(t, days)
        booked = {s.pk for d in days for s, _ in load[d]["schools"]}
        schools = list(School.objects.filter(team=t).order_by("name"))
        teams.append(dict(
            id=t, name=tname, total=len(schools), booked=len(booked),
            days=[dict(day=d, name=WEEKDAY_NAMES[d.weekday()], schools=load[d]["schools"], teachers=load[d]["teachers"])
                  for d in days if load[d]["schools"]],
            missing=[s for s in schools if s.pk not in booked],
        ))
    subs = (School.objects.annotate(n=Count("portal_submissions"))
            .filter(n__gt=0).order_by("team", "name"))
    last_subs = []
    for s in subs:
        last = s.portal_submissions.first()
        last_subs.append(dict(school=s, last=last, count=s.n))
    base = request.build_absolute_uri("/")[:-1]
    return render(request, "dashboard/school_portal/admin.html", {
        "win": win, "weekday_choices": [(d, WEEKDAY_NAMES[d]) for d in [6, 0, 1, 2, 3, 4, 5]],
        "days_count": len(days), "teams": teams, "subs": last_subs,
        "total_schools": School.objects.count(),
        "links": {
            "home": base + reverse("school_portal"),
            "data": base + reverse("school_portal_data"),
            "booking": base + reverse("school_portal_booking"),
        },
    })
