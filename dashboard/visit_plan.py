"""خطة الزيارات: جدول مدارس كل فريق وحالة إنجازها."""

from collections import defaultdict
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from members.models import MemberAccess

WEEKDAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
STATUS_LABEL = {"done": "أُنجزت", "today": "اليوم", "late": "متأخرة", "upcoming": "قادمة"}


def _member(user):
    if not user.is_authenticated or user.is_superuser:
        return None
    access = MemberAccess.objects.select_related("member").filter(user=user).first()
    return access.member if access else None


def can_view_plan(user, team_id):
    if user.is_superuser:
        return True
    m = _member(user)
    return bool(m and (m.role == "supervisor" or m.team == team_id))


def can_edit_plan(user, team_id):
    """إضافة/تعديل/حذف مدارس الخطة: المقرر ورئيس الفريق (لفريقهما) والمشرف العام ومدير النظام.
    الفاحصون يطّلعون فقط."""
    if user.is_superuser:
        return True
    m = _member(user)
    return bool(m and (
        m.role == "supervisor"
        or (m.role in ("leader", "secretary") and m.team == team_id)
    ))


def plan_items(team_id, today=None):
    """زيارات الفريق مع عدد الاستمارات وحالة كل مدرسة."""
    from forms_library.models import PhysicsAudit
    from schools.models import SchoolVisit

    today = today or timezone.localdate()
    visits = list(
        SchoolVisit.objects.filter(team=team_id).select_related("school").order_by("visit_date", "order", "id")
    )
    counts = defaultdict(int)
    last = {}
    for school_id, visit_date in PhysicsAudit.objects.filter(team=team_id).values_list("school_id", "visit_date"):
        counts[school_id] += 1
        if visit_date and (school_id not in last or visit_date > last[school_id]):
            last[school_id] = visit_date
    items = []
    for v in visits:
        n = counts.get(v.school_id, 0)
        if n:
            status = "done"
        elif v.visit_date == today:
            status = "today"
        elif v.visit_date < today:
            status = "late"
        else:
            status = "upcoming"
        items.append({
            "visit": v,
            "school": v.school,
            "forms": n,
            "last_form": last.get(v.school_id),
            "status": status,
            "status_label": STATUS_LABEL[status],
        })
    return items


def plan_summary(team_id, today=None):
    today = today or timezone.localdate()
    items = plan_items(team_id, today)
    due = [i for i in items if i["visit"].visit_date <= today]
    done_due = [i for i in due if i["status"] == "done"]
    return {
        "total": len(items),
        "done": sum(1 for i in items if i["status"] == "done"),
        "due": len(due),
        "done_due": len(done_due),
        "late": [i for i in items if i["status"] == "late"],
        "today": [i for i in items if i["visit"].visit_date == today],
        "compliance": round(len(done_due) / len(due) * 100) if due else 100,
        "progress": round(sum(1 for i in items if i["status"] == "done") / len(items) * 100) if items else 0,
        "has_plan": bool(items),
    }


def today_school_ids(team_id, today=None):
    from schools.models import SchoolVisit

    today = today or timezone.localdate()
    return set(SchoolVisit.objects.filter(team=team_id, visit_date=today).values_list("school_id", flat=True))


def can_set_window(user):
    """تحديد فترة الفحص (للجميع): مدير النظام والمشرف العام."""
    if user.is_superuser:
        return True
    m = _member(user)
    return bool(m and m.role == "supervisor")


def window_info(team_id, today=None):
    """فترة الفحص المحددة في بوابة المدارس وأيامها وسقف اليوم لهذا الفريق."""
    from schools.models import BookingWindow
    from schools.portal import _days, team_caps

    today = today or timezone.localdate()
    win = BookingWindow.current()
    days = _days(win)
    return {"win": win, "days": days, "future": [d for d in days if d > today],
            "caps": team_caps(team_id, len(days)) if days else None}


def custom_days(start, n, today=None):
    """أيام عمل تبدأ من تاريخ يختاره الفريق، بعدد معيّن (أيام العمل والعطل من إعدادات الفترة)."""
    from datetime import timedelta

    from schools.models import BookingWindow

    win = BookingWindow.current()
    wd = set(win.weekdays or [6, 0, 1, 2, 3])
    closed = win.closed_set()
    out, d = [], start
    while len(out) < n and d < start + timedelta(days=400):
        if d.weekday() in wd and d not in closed:
            out.append(d)
        d += timedelta(days=1)
    return out


def _period_from(data):
    """بداية الفترة وعدد أيامها من الطلب (لتوزيع الفريق)، أو (None, None)."""
    start = _parse_date(data.get("p_start"))
    try:
        n = max(1, min(60, int(data.get("p_days") or 0)))
    except ValueError:
        n = 0
    return (start, n) if start and n else (None, None)


def _seed(data):
    """رقم الاحتمال (النرد): 0 = التوزيع الأساسي."""
    try:
        return max(0, min(999999, int(data.get("seed") or 0)))
    except ValueError:
        return 0


def propose_distribution(team_id, today=None, start=None, n=None, seed=0):
    """توزيع متوازن مقترح لجميع مدارس الفريق على أيام الفترة المختارة (إعادة تسكين كاملة):
    لا يُعتمد على أي تاريخ سابق؛ الأكثر معلمين أولًا، وكل مدرسة على اليوم الأقل معلمين
    ما دام لم يبلغ سقف المدارس في اليوم."""
    from django.db.models import Count

    from forms_library.models import PhysicsAudit
    from schools.models import School, SchoolVisit, TeacherRoster

    info = window_info(team_id, today)
    if start and n:
        from schools.portal import team_caps

        today = today or timezone.localdate()
        cd = custom_days(start, n)
        info = dict(info, days=cd, future=[d for d in cd if d > today], caps=team_caps(team_id, len(cd)), custom=True)
    days = info["future"]
    if not days:
        return info, [], {}
    cap = info["caps"]["max_schools"]
    counts = dict(TeacherRoster.objects.filter(school__team=team_id, reserve=False, excluded=False)
                  .values_list("school").annotate(n=Count("id")))
    done = set(PhysicsAudit.objects.filter(team=team_id).exclude(school=None).values_list("school_id", flat=True))
    visits = {v.school_id: v for v in SchoolVisit.objects.filter(team=team_id)}
    load = {d: {"n": 0, "t": 0, "schools": []} for d in days}
    moves = []
    for school in School.objects.filter(team=team_id).order_by("name"):
        v = visits.get(school.pk)
        kind = "done" if school.pk in done else ("booked" if v and v.booked_at else "new")
        moves.append({"school": school, "n": counts.get(school.pk, 0), "old": v.visit_date if v else None, "kind": kind})
    import random

    def place(rnd):
        """توزيع واحد؛ rnd=None ← التوزيع الأساسي الحتمي."""
        ld = {d: {"n": 0, "t": 0, "schools": []} for d in days}
        ms = [dict(m) for m in moves]
        if rnd:
            jitter = {m["school"].pk: rnd.uniform(-3, 3) for m in ms}
            ms.sort(key=lambda m: (-(m["n"] + jitter[m["school"].pk]), m["school"].name))
        else:
            ms.sort(key=lambda m: (-m["n"], m["school"].name))
        for m in ms:
            free = [d for d in days if ld[d]["n"] < cap] or days
            if rnd:
                low = min(ld[x]["t"] for x in free)
                d = rnd.choice([x for x in free if ld[x]["t"] <= low + 3])
            else:
                d = min(free, key=lambda x: (ld[x]["t"], ld[x]["n"], x))
            m["new"] = d
            ld[d]["n"] += 1
            ld[d]["t"] += m["n"]
            ld[d]["schools"].append((m["school"], m["n"], m["kind"]))
        spread = max(v["t"] for v in ld.values()) - min(v["t"] for v in ld.values())
        return spread, ms, ld

    if seed:
        # احتمال مختلف لكنه متوازن: أفضل 1 من 60 محاولة عشوائية مشتقة من رقم النرد
        best = min((place(random.Random(seed * 1000 + k)) for k in range(60)), key=lambda r: r[0])
    else:
        best = place(None)
    _, moves, load = best
    return info, moves, load


@login_required(login_url="/login/")
def visit_plan(request, team_id):
    from schools.models import SchoolVisit

    from .views import TEAMS

    team = next((t for t in TEAMS if t["id"] == team_id), None)
    if team is None:
        raise Http404("الفريق غير موجود")
    if not can_view_plan(request.user, team_id):
        raise PermissionDenied("خطة الزيارات لأعضاء الفريق والمشرف العام")
    can_edit = can_edit_plan(request.user, team_id)

    if request.method == "POST":
        if not can_edit:
            raise PermissionDenied("تعديل الخطة للمقرر ورئيس الفريق والمشرف العام ومدير النظام")
        return _handle_post(request, team_id)
    if can_edit and request.GET.get("send_info") == "1":
        return _send_info(request, team_id)

    today = timezone.localdate()
    items = plan_items(team_id, today)
    days = []
    by_day = defaultdict(list)
    for i in items:
        by_day[i["visit"].visit_date].append(i)
    for d in sorted(by_day):
        lst = by_day[d]
        days.append({
            "date": d,
            "weekday": WEEKDAYS[d.weekday()],
            "items": lst,
            "is_today": d == today,
            "is_past": d < today,
            "done": sum(1 for i in lst if i["status"] == "done"),
            "locations": sorted({i["visit"].location for i in lst if i["visit"].location}),
        })
    summary = plan_summary(team_id, today)
    try:
        from schools.roster import coverage_by_school

        tcov = coverage_by_school(team_id)
    except Exception:
        tcov = {}
    from .school_students import team_student_counts

    from .school_students import team_new_counts

    scount = team_student_counts(team_id)
    ncount = team_new_counts(team_id)
    subjects = _school_subjects(team_id, [i["school"].id for d in days for i in d["items"]])
    from django.db.models import Count as _Count

    from schools.models import TeacherRoster as _TR

    tcount = dict(_TR.objects.filter(school__team=team_id, reserve=False, excluded=False)
                  .values_list("school").annotate(n=_Count("id")))
    from schools.portal import canonical_subject as _canon

    for d in days:
        d["teachers"] = sum(tcount.get(i["school"].id, 0) for i in d["items"])
        per_subj = defaultdict(int)
        for i in d["items"]:
            i["teachers"] = tcount.get(i["school"].id, 0)
            i["subjects"] = subjects.get(i["school"].id, [])
            i["tcov"] = tcov.get(i["school"].id)
            i["students"] = scount.get(i["school"].id, 0)
            i["students_new"] = ncount.get(i["school"].id, 0)
            mine = defaultdict(int)
            for g in i["subjects"]:
                c = sum(1 for t in g["teachers"] if not t["excluded"])
                per_subj[_canon(g["name"])] += c
                mine[_canon(g["name"])] += c
            # عدد معلمي المدرسة في كل مادة (الأكثر أولًا)
            i["subj_counts"] = sorted(((k, v) for k, v in mine.items() if v), key=lambda kv: (-kv[1], kv[0]))
        d["students"] = sum(i["students"] for i in d["items"])
        # عدد المعلمين لكل مادة تدريسية في اليوم (الأكثر أولًا)
        d["subj_counts"] = sorted(((k, v) for k, v in per_subj.items() if v), key=lambda kv: (-kv[1], kv[0]))
    winfo = window_info(team_id, today)
    proposal = None
    p_start, p_days = _period_from(request.GET)
    if can_edit and request.GET.get("propose") == "1":
        seed = _seed(request.GET)
        pinfo, moves, pload = propose_distribution(team_id, today, p_start, p_days, seed)
        loads = [pload[d]["t"] for d in pinfo["future"]] or [0]
        import random as _r
        proposal = {
            "seed": seed, "next_seed": _r.randint(1, 999999), "spread": max(loads) - min(loads),
            "start": p_start, "n": p_days, "caps": pinfo["caps"], "custom": bool(p_start),
            "first": pinfo["days"][0] if pinfo["days"] else None, "last": pinfo["days"][-1] if pinfo["days"] else None,
            "moves": moves,
            "changed": sum(1 for m in moves if m["old"] != m["new"]),
            "days": [{"date": d, "weekday": WEEKDAYS[d.weekday()], "n": pload[d]["n"], "t": pload[d]["t"],
                      "schools": pload[d]["schools"]} for d in pinfo["future"]],
        }
    weeks, week_cols = _calendar_weeks(days, extra=winfo["days"])
    if request.GET.get("export") == "xlsx":
        from .visit_plan_export import export_plan_xlsx

        return export_plan_xlsx(team_id, team["name"], days, summary, weeks=weeks, week_cols=week_cols)
    if request.GET.get("print") in ("week", "day"):
        # نسخة للطباعة / الحفظ PDF من المتصفح (التقويم الأسبوعي أو الخط الزمني اليومي)
        return render(request, "dashboard/visit_plan_print.html", {
            "mode": request.GET["print"], "team_name": team["name"], "days": days, "weeks": weeks,
            "week_cols": week_cols, "summary": summary, "winfo": winfo, "now": timezone.localtime(),
            "total_teachers": sum(d["teachers"] for d in days), "total_students": sum(d["students"] for d in days),
            "back_url": request.path,
        })
    return render(request, "dashboard/visit_plan.html", {
        "team": {"id": team_id, "name": "خطة الزيارات – " + team["name"], "scope": team["scope"]},
        "team_id": team_id,
        "team_name": team["name"],
        "page_title": "خطة الزيارات",
        "days": days,
        "weeks": weeks,
        "week_cols": week_cols,
        "past_days": [d for d in days if d["is_past"]],
        "past_stats": {
            "schools": sum(len(d["items"]) for d in days if d["is_past"]),
            "done": sum(d["done"] for d in days if d["is_past"]),
            "late": sum(1 for d in days if d["is_past"] for i in d["items"] if i["status"] == "late"),
        },
        "summary": summary,
        "can_edit": can_edit,
        "can_set_window": can_set_window(request.user),
        "winfo": winfo,
        "win_days": set(winfo["days"]),
        "proposal": proposal,
        "today": today,
        "free_schools": _free_schools(team_id) if can_edit else [],
        "type_choices": ["حكومي", "خاص"],
        "students_total": sum(scount.values()),
    })


def _school_subjects(team_id, school_ids):
    """{school_id: [{"name", "teachers": [...], "count", "sections", "done"}]} من كشف المعلمين، مرتبة حسب المادة."""
    try:
        from schools.models import TeacherRoster
        from schools.roster import audited_keys, is_audited
    except Exception:
        return {}
    if not school_ids:
        return {}
    keys, files = audited_keys(team_id, school_ids)
    rows = TeacherRoster.objects.filter(team=team_id, school_id__in=school_ids, reserve=False).order_by("subject", "name")
    out = defaultdict(dict)
    for r in rows:
        name = " ".join((r.subject or "").split()) or "غير محددة"
        g = out[r.school_id].setdefault(name, {"name": name, "teachers": [], "sections": 0, "done": 0})
        done = (not r.excluded) and bool(r.family) and is_audited(r, keys, files)
        g["teachers"].append({"name": r.name, "sections": r.sections, "section_names": r.section_names,
                              "done": done, "excluded": r.excluded})
        g["sections"] += r.sections or 0
        g["done"] += 1 if done else 0
    res = {}
    for sid, groups in out.items():
        lst = sorted(groups.values(), key=lambda g: g["name"])
        for g in lst:
            g["count"] = len(g["teachers"])
        res[sid] = lst
    return res


def _calendar_weeks(days, extra=()):
    """تجميع أيام الخطة في أسابيع (الأحد–الخميس، وتُضاف الجمعة/السبت إن وُجدت فيها زيارات) للعرض التقويمي."""
    from datetime import timedelta

    if not days and not extra:
        return [], []
    # ترتيب أيام الأسبوع العماني: الأحد أولًا (weekday: الأحد=6)
    order = [6, 0, 1, 2, 3, 4, 5]
    used = {d["date"].weekday() for d in days}
    cols = [w for w in order if w in (6, 0, 1, 2, 3) or w in used]
    by_date = {d["date"]: d for d in days}
    weeks = {}
    for dt in [d["date"] for d in days] + list(extra):
        start = dt - timedelta(days=(dt.weekday() + 1) % 7)  # الأحد بداية الأسبوع
        weeks.setdefault(start, None)
    out = []
    for start in sorted(weeks):
        cells = []
        for w in cols:
            dt = start + timedelta(days=(w + 1) % 7)
            cells.append({"date": dt, "day": by_date.get(dt)})
        out.append({"start": start, "cells": cells})
    return out, [WEEKDAYS[w] for w in cols]


def _free_schools(team_id):
    """مدارس الفريق غير المدرجة في الخطة (لإضافتها)."""
    from schools.models import School

    return list(School.objects.filter(team=team_id, visit_plan__isnull=True).order_by("name"))


def _parse_date(raw):
    try:
        return date.fromisoformat(raw or "")
    except ValueError:
        return None


def _handle_post(request, team_id):
    from django.db import IntegrityError, transaction

    from forms_library.models import PhysicsAudit
    from schools.models import School, SchoolVisit

    from .audit import log_action

    action = request.POST.get("action", "update")
    back = request.path

    if action == "window":
        return _set_window(request, team_id, back)
    if action == "apply_plan":
        return _apply_plan(request, team_id, back)
    if action == "move":
        return _move_visit(request, team_id)
    if action == "day_location":
        return _day_location(request, team_id)
    if action == "send_email":
        return _send_email(request, team_id, back)

    if action == "add":
        visit_date = _parse_date(request.POST.get("visit_date"))
        if not visit_date:
            messages.error(request, "اختر تاريخ الزيارة.")
            return redirect(back + "#add")
        location = request.POST.get("location", "").strip()[:200]
        school_id = request.POST.get("school_id", "").strip()
        if school_id and school_id != "new":
            school = get_object_or_404(School, pk=school_id, team=team_id)
            if SchoolVisit.objects.filter(school=school).exists():
                messages.error(request, f"«{school.name}» موجودة في الخطة مسبقًا.")
                return redirect(back + "#add")
        else:
            name = request.POST.get("name", "").strip()[:255]
            code = request.POST.get("code", "").strip()[:30]
            if not name or not code:
                messages.error(request, "أدخل اسم المدرسة ورمزها.")
                return redirect(back + "#add")
            other = School.objects.filter(code=code).first()
            if other:
                messages.error(request, f"الرمز {code} مستخدم لمدرسة «{other.name}» (الفريق {other.team}).")
                return redirect(back + "#add")
            school = School.objects.create(
                name=name, code=code, team=team_id,
                wilayat=request.POST.get("wilayat", "").strip()[:60],
                school_type=request.POST.get("school_type", "").strip()[:20],
            )
            log_action("create", target_type="مدرسة", target_id=school.pk,
                       description=f"{school.name} ({school.code})", team=team_id)
        order = SchoolVisit.objects.filter(team=team_id, visit_date=visit_date).count() + 1
        visit = SchoolVisit.objects.create(
            school=school, team=team_id, visit_date=visit_date, location=location, order=order
        )
        log_action("create", target_type="خطة الزيارات", target_id=visit.pk,
                   description=f"{school.name}: {visit_date}", team=team_id)
        messages.success(request, f"أُضيفت «{school.name}» إلى الخطة يوم {visit_date.strftime('%Y/%m/%d')}.")
        return redirect(back + f"#v{visit.pk}")

    visit = get_object_or_404(SchoolVisit, pk=request.POST.get("visit_id"), team=team_id)
    school = visit.school

    if action == "delete":
        name = school.name
        vid = visit.pk
        has_forms = PhysicsAudit.objects.filter(school=school).exists()
        with transaction.atomic():
            visit.delete()
            if not has_forms:
                school.delete()
        log_action("delete", target_type="خطة الزيارات", target_id=vid,
                   description=name + ("" if not has_forms else " (أُبقيت المدرسة لوجود استمارات)"), team=team_id)
        if has_forms:
            messages.success(request, f"حُذفت «{name}» من الخطة، وبقيت في قائمة المدارس لأن لها استمارات محفوظة.")
        else:
            messages.success(request, f"حُذفت «{name}» من الخطة ومن قائمة مدارس الفريق.")
        return redirect(back)

    # تعديل
    new_date = _parse_date(request.POST.get("visit_date"))
    if not new_date:
        messages.error(request, "تاريخ غير صحيح.")
        return redirect(back + f"#v{visit.pk}")
    old = visit.visit_date
    visit.visit_date = new_date
    visit.location = request.POST.get("location", "").strip()[:200]
    changes = []
    name = request.POST.get("name", "").strip()[:255]
    if name and name != school.name:
        changes.append("الاسم")
        school.name = name
    code = request.POST.get("code", "").strip()[:30]
    if code and code != school.code:
        if School.objects.filter(code=code).exclude(pk=school.pk).exists():
            messages.error(request, f"الرمز {code} مستخدم لمدرسة أخرى.")
            return redirect(back + f"#v{visit.pk}")
        changes.append("الرمز")
        school.code = code
    for field, label in (("wilayat", "الولاية"), ("school_type", "النوع")):
        if field in request.POST:
            val = request.POST.get(field, "").strip()
            if val != getattr(school, field):
                changes.append(label)
                setattr(school, field, val)
    try:
        with transaction.atomic():
            school.save()
            visit.save()
    except IntegrityError:
        messages.error(request, "تعذّر الحفظ: تحقق من البيانات.")
        return redirect(back + f"#v{visit.pk}")
    desc = f"{school.name}: {old} ← {new_date}" + (f" · {'، '.join(changes)}" if changes else "")
    log_action("update", target_type="خطة الزيارات", target_id=visit.pk, description=desc, team=team_id)
    messages.success(request, f"تم حفظ تعديلات «{school.name}».")
    if old != new_date:
        # تنبيه المدرسة وممثليها بتغيير الموعد، وتسجيله في «تغييرات المواعيد» ببوابة المدارس
        try:
            from schools.portal import notify_change, staff_name
            to = notify_change(request, school, old, new_date, staff_name(request.user), "")
            if to:
                messages.info(request, "📧 أُرسل تنبيه بالموعد الجديد إلى بريد المدرسة وممثليها: " + "، ".join(to))
        except Exception:  # noqa: BLE001
            pass
    return redirect(back + f"#v{visit.pk}")


# ---------------------------------------------------------------- فترة الفحص والتوزيع والسحب
def _set_window(request, team_id, back):
    """بداية الفحص + عدد أيام العمل ← نهاية الفترة (تُتخطّى العطل والأيام غير المحددة)."""
    from datetime import timedelta

    from schools.models import BookingWindow

    from .audit import log_action

    if not can_set_window(request.user):
        raise PermissionDenied("تحديد فترة الفحص لمدير النظام والمشرف العام")
    win = BookingWindow.current()
    start = _parse_date(request.POST.get("start_date"))
    try:
        n = max(1, min(60, int(request.POST.get("n_days", "10"))))
    except ValueError:
        n = 10
    if not start:
        messages.error(request, "اختر تاريخ بداية الفحص.")
        return redirect(back)
    if not win.weekdays:
        win.weekdays = [6, 0, 1, 2, 3]  # الأحد – الخميس
    closed, wd = win.closed_set(), set(win.weekdays)
    d, got, end = start, 0, start
    while got < n and d < start + timedelta(days=400):
        if d.weekday() in wd and d not in closed:
            got += 1
            end = d
        d += timedelta(days=1)
    win.start_date, win.end_date = start, end
    win.save()
    log_action("update", target_type="فترة الفحص", description=f"{start} → {end} ({n} أيام عمل)", team=team_id)
    messages.success(request, f"فترة الفحص: من {start:%d/%m/%Y} إلى {end:%d/%m/%Y} ({n} أيام عمل) لجميع الفرق.")
    return redirect(back)


def _apply_plan(request, team_id, back):
    from django.db import transaction

    from schools.models import SchoolVisit

    from .audit import log_action

    p_start, p_days = _period_from(request.POST)
    _, moves, _ = propose_distribution(team_id, None, p_start, p_days, _seed(request.POST))
    changed = 0
    notified = []
    with transaction.atomic():
        for m in moves:
            if m["old"] == m["new"]:
                continue
            order = SchoolVisit.objects.filter(team=team_id, visit_date=m["new"]).count() + 1
            SchoolVisit.objects.update_or_create(school=m["school"], defaults={"team": team_id, "visit_date": m["new"], "order": order})
            changed += 1
            if m["old"] and m["old"] > timezone.localdate():
                notified.append(m)
    # تنبيه المدارس التي كان لها موعد قادم فتغيّر
    try:
        from schools.portal import notify_change, staff_name
        for m in notified:
            notify_change(request, m["school"], m["old"], m["new"], staff_name(request.user), "")
    except Exception:  # noqa: BLE001
        pass
    log_action("update", target_type="خطة الزيارات", description=f"توزيع متوازن: نُقلت {changed} مدرسة", team=team_id)
    messages.success(request, f"⚖️ طُبّق التوزيع المتوازن: {changed} مدرسة وُزّعت على أيام الفحص."
                     + (f" وأُرسل تنبيه لـ{len(notified)} مدرسة تغيّر موعدها القادم." if notified else ""))
    return redirect(back)


def _move_visit(request, team_id):
    """سحب بطاقة المدرسة إلى يوم آخر في التقويم."""
    from django.http import JsonResponse

    from schools.models import SchoolVisit

    from .audit import log_action

    visit = get_object_or_404(SchoolVisit.objects.select_related("school"), pk=request.POST.get("visit_id"), team=team_id)
    new_date = _parse_date(request.POST.get("visit_date"))
    if not new_date:
        return JsonResponse({"ok": False, "error": "تاريخ غير صحيح."}, status=400)
    old = visit.visit_date
    if old == new_date:
        return JsonResponse({"ok": True, "same": True})
    visit.visit_date = new_date
    visit.order = SchoolVisit.objects.filter(team=team_id, visit_date=new_date).count() + 1
    visit.save(update_fields=["visit_date", "order", "updated_at"])
    log_action("update", target_type="خطة الزيارات", target_id=visit.pk,
               description=f"{visit.school.name}: {old} ← {new_date} (سحب)", team=team_id)
    to = []
    try:
        from schools.portal import notify_change, staff_name
        to = notify_change(request, visit.school, old, new_date, staff_name(request.user), "")
    except Exception:  # noqa: BLE001
        pass
    msg = f"نُقلت «{visit.school.name}» إلى {WEEKDAYS[new_date.weekday()]} {new_date:%d/%m/%Y}."
    if to:
        msg += " 📧 أُرسل تنبيه إلى بريد المدرسة وممثليها."
    messages.success(request, msg)
    return JsonResponse({"ok": True})


def _day_location(request, team_id):
    """موقع الفحص ليوم كامل (لجميع مدارس الفريق في ذلك اليوم) من التقويم مباشرة."""
    from django.http import JsonResponse

    from schools.models import SchoolVisit

    from .audit import log_action

    day = _parse_date(request.POST.get("visit_date"))
    loc = request.POST.get("location", "").strip()[:200]
    if not day:
        return JsonResponse({"ok": False, "error": "تاريخ غير صحيح."}, status=400)
    n = SchoolVisit.objects.filter(team=team_id, visit_date=day).update(location=loc)
    if not n:
        return JsonResponse({"ok": False, "error": "لا توجد مدارس في هذا اليوم."}, status=400)
    log_action("update", target_type="خطة الزيارات", description=f"موقع الفحص يوم {day}: {loc or '—'} ({n} مدارس)", team=team_id)
    messages.success(request, f"📍 موقع الفحص يوم {WEEKDAYS[day.weekday()]} {day:%d/%m/%Y}: {loc or 'بلا موقع'}.")
    return JsonResponse({"ok": True, "n": n})


# ---------------------------------------------------------------- إرسال الخطة PDF للمدارس (بريد / واتساب)
PDF_SALT = "visit-plan-pdf"


def _browser_exe():
    """متصفح Edge أو Chrome على الجهاز لتحويل الصفحة إلى PDF (دون مكتبات إضافية)."""
    import os
    import shutil

    for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"):
        if os.path.exists(p):
            return p
    for n in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser"):
        if shutil.which(n):
            return shutil.which(n)
    return None


def _plan_data(team_id):
    """نفس بيانات صفحة الخطة: الأيام بمدارسها والأعداد."""
    from collections import defaultdict as _dd

    from django.db.models import Count as _Count

    from schools.models import TeacherRoster as _TR
    from schools.portal import canonical_subject as _canon

    from .school_students import team_student_counts

    today = timezone.localdate()
    days = []
    by_day = defaultdict(list)
    for i in plan_items(team_id, today):
        by_day[i["visit"].visit_date].append(i)
    for d in sorted(by_day):
        lst = by_day[d]
        days.append({"date": d, "weekday": WEEKDAYS[d.weekday()], "items": lst, "is_today": d == today,
                     "is_past": d < today, "done": sum(1 for i in lst if i["status"] == "done"),
                     "locations": sorted({i["visit"].location for i in lst if i["visit"].location})})
    summary = plan_summary(team_id, today)
    subjects = _school_subjects(team_id, [i["school"].id for d in days for i in d["items"]])
    tcount = dict(_TR.objects.filter(school__team=team_id, reserve=False, excluded=False)
                  .values_list("school").annotate(n=_Count("id")))
    scount = team_student_counts(team_id)
    for d in days:
        for i in d["items"]:
            i["teachers"] = tcount.get(i["school"].id, 0)
            i["students"] = scount.get(i["school"].id, 0)
            mine = _dd(int)
            for g in subjects.get(i["school"].id, []):
                mine[_canon(g["name"])] += sum(1 for t in g["teachers"] if not t["excluded"])
            i["subj_counts"] = sorted(((k, v) for k, v in mine.items() if v), key=lambda kv: (-kv[1], kv[0]))
        d["teachers"] = sum(i["teachers"] for i in d["items"])
        d["students"] = sum(i["students"] for i in d["items"])
    return days, summary


def plan_pdf(team_id, dates=None):
    """(محتوى، اسم الملف، النوع): PDF عبر Edge/Chrome، وإن تعذّر فصفحة HTML تُفتح وتُطبع."""
    import os
    import subprocess
    import tempfile

    from django.template.loader import render_to_string

    from .views import TEAMS

    team = next((t for t in TEAMS if t["id"] == team_id), {"name": f"الفريق {team_id}"})
    days, summary = _plan_data(team_id)
    if dates:
        days = [d for d in days if d["date"] in dates]
    html = render_to_string("dashboard/visit_plan_print.html", {
        "mode": "day", "pdf": True, "team_name": team["name"], "days": days, "weeks": [], "week_cols": [],
        "summary": summary, "winfo": window_info(team_id), "now": timezone.localtime(),
        "total_teachers": sum(d["teachers"] for d in days), "total_students": sum(d["students"] for d in days),
        "back_url": "",
    })
    stamp = timezone.localtime().strftime("%Y%m%d")
    name = f"visit_plan_team{team_id}_{dates[0]:%Y%m%d}" if dates and len(dates) == 1 else f"visit_plan_team{team_id}_{stamp}"
    exe = _browser_exe()
    if exe:
        with tempfile.TemporaryDirectory() as tmp:
            src, out = os.path.join(tmp, "plan.html"), os.path.join(tmp, "plan.pdf")
            with open(src, "w", encoding="utf-8") as f:
                f.write(html)
            try:
                subprocess.run([exe, "--headless=new", "--disable-gpu", "--no-first-run", "--no-pdf-header-footer",
                                f"--user-data-dir={os.path.join(tmp, 'profile')}", f"--print-to-pdf={out}",
                                "file:///" + src.replace("\\", "/")],
                               timeout=90, capture_output=True,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if os.path.exists(out) and os.path.getsize(out) > 500:
                    with open(out, "rb") as f:
                        return f.read(), name + ".pdf", "application/pdf"
            except Exception:  # noqa: BLE001
                pass
    return html.encode("utf-8"), name + ".html", "text/html"


def plan_pdf_token(team_id, dates=None):
    from django.core import signing

    return signing.dumps({"t": team_id, "d": [d.isoformat() for d in (dates or [])]}, salt=PDF_SALT, compress=True)


def plan_pdf_public(request, token):
    """رابط الخطة PDF المرسل للمدارس (موقّع، صالح 60 يومًا، بلا تسجيل دخول)."""
    from datetime import date as _date

    from django.core import signing
    from django.http import Http404, HttpResponse

    try:
        data = signing.loads(token, salt=PDF_SALT, max_age=60 * 86400)
    except signing.BadSignature:
        raise Http404("الرابط غير صالح أو منتهي")
    dates = [_date.fromisoformat(x) for x in data.get("d") or []]
    content, name, mime = plan_pdf(int(data["t"]), dates or None)
    resp = HttpResponse(content, content_type=mime)
    resp["Content-Disposition"] = f'inline; filename="{name}"'
    return resp


def _send_scope(team_id, request_data):
    """(التواريخ، [(المدرسة، اليوم)]) حسب النطاق: يوم واحد أو الخطة كاملة."""
    from schools.models import SchoolVisit

    scope = request_data.get("scope", "all")
    qs = SchoolVisit.objects.filter(team=team_id).select_related("school").prefetch_related("school__representatives")
    dates = None
    if scope == "day":
        day = _parse_date(request_data.get("date"))
        if not day:
            return None, []
        qs = qs.filter(visit_date=day)
        dates = [day]
    return dates, [(v.school, v.visit_date, v.location) for v in qs.order_by("visit_date", "order")]


def _send_info(request, team_id):
    """بيانات نافذة الإرسال: المدارس والممثلون وروابط واتساب ورابط PDF."""
    from urllib.parse import quote

    from django.http import JsonResponse
    from django.urls import reverse

    from schools.portal import _recipients

    from .school_send import email_configured, wa_number

    dates, items = _send_scope(team_id, request.GET)
    url = request.build_absolute_uri(reverse("visit_plan_pdf_public", args=[plan_pdf_token(team_id, dates)]))
    rows = []
    for school, day, loc in items:
        reps = []
        for r in school.representatives.all():
            n = wa_number(r.phone)
            if not n:
                continue
            text = (f"السلام عليكم، {r.name}\nموعد زيارة فريق الفحص والتدقيق لمدرسة {school.name}: "
                    f"{WEEKDAYS[day.weekday()]} {day:%d/%m/%Y}" + (f" – {loc}" if loc else "")
                    + f"\nخطة الزيارة (PDF): {url}\nقسم الدراسات التطويرية للتقويم التربوي")
            reps.append({"name": r.name, "phone": r.phone, "wa": f"https://wa.me/{n}?text={quote(text)}"})
        rows.append({"school": school.name, "date": f"{WEEKDAYS[day.weekday()]} {day:%d/%m}",
                     "emails": _recipients(school), "reps": reps})
    return JsonResponse({"ok": True, "pdf_url": url, "rows": rows, "email_on": email_configured(),
                         "local": request.get_host().split(":")[0] in ("127.0.0.1", "localhost")})


def _send_email(request, team_id, back):
    """إرسال الخطة PDF بالبريد إلى كل مدرسة في النطاق (بريد المدرسة وممثليها)، في الخلفية."""
    import threading

    from django.http import JsonResponse

    from schools.portal import _recipients

    from .audit import log_action
    from .school_send import email_configured

    if not email_configured():
        return JsonResponse({"ok": False, "error": "البريد الصادر غير مفعّل في النظام (email_settings.json)."}, status=400)
    dates, items = _send_scope(team_id, request.POST)
    jobs = [(school, day, loc, _recipients(school)) for school, day, loc in items]
    jobs = [j for j in jobs if j[3]]
    if not jobs:
        return JsonResponse({"ok": False, "error": "لا توجد عناوين بريد للمدارس في هذا النطاق."}, status=400)

    def work():
        from django.core.mail import EmailMessage
        from django.db import close_old_connections

        close_old_connections()
        try:
            content, name, mime = plan_pdf(team_id, dates)
            for school, day, loc, to in jobs:
                body = (f"السلام عليكم ورحمة الله وبركاته،\n\nنفيدكم بموعد زيارة فريق الفحص والتدقيق لمدرسة {school.name}:\n"
                        f"{WEEKDAYS[day.weekday()]} {day:%d/%m/%Y}" + (f" – {loc}" if loc else "")
                        + "\n\nمرفق خطة الزيارة.\n\nقسم الدراسات التطويرية للتقويم التربوي – محافظة مسقط")
                m = EmailMessage(f"موعد زيارة الفحص والتدقيق – {school.name}", body, None, to)
                m.attach(name, content, mime)
                try:
                    m.send()
                except Exception:  # noqa: BLE001
                    pass
        finally:
            close_old_connections()

    threading.Thread(target=work, daemon=True).start()
    log_action("update", target_type="خطة الزيارات", team=team_id,
               description=f"إرسال الخطة PDF بالبريد إلى {len(jobs)} مدرسة" + (f" (يوم {dates[0]})" if dates else " (الخطة كاملة)"))
    return JsonResponse({"ok": True, "n": len(jobs)})
