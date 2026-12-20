"""طلبة المدارس: عرض كشف الطلبة لكل مدرسة من مدارس الفريق، واستيراده وتصديره بصيغة ملف الكشف."""

from collections import defaultdict

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render

from .visit_plan import _member, can_edit_plan, can_view_plan

MAX_UPLOAD = 60 * 1024 * 1024


def team_student_counts(team_id):
    """{رقم المدرسة: عدد الطلبة} لمدارس الفريق."""
    from schools.models import Student

    return dict(
        Student.objects.filter(school__team=team_id).values_list("school_id").annotate(n=Count("id")).values_list("school_id", "n")
    )


def team_new_counts(team_id):
    """{رقم المدرسة: عدد الطلبة المضافين من الاستمارات وغير الموجودين في الكشف}."""
    from schools.models import Student

    return dict(
        Student.objects.filter(school__team=team_id, source="form").values_list("school_id").annotate(n=Count("id")).values_list("school_id", "n")
    )


def _return_audits_for_student(request, st, team_id):
    """حذف طالب مضاف من الاستمارة: تُحذف حالة تعديل درجته من كل استمارة فيها، وتُرجع الاستمارة للفاحص
    إلى «الاستمارات المرجعة» مع رسالة في البريد الداخلي."""
    from django.db import transaction
    from django.utils import timezone

    from forms_library.models import PhysicsAudit
    from schools.students import norm_name, norm_no

    from .audit import log_action
    from .reviews import _notify, add_review

    reason = (request.POST.get("reason") or "").strip()[:200] or "غير موجود في كشف طلبة المدرسة"
    key, num = norm_name(st.name), norm_no(st.entered_number)
    audits = PhysicsAudit.objects.filter(school=st.school).select_related("examiner", "school")
    if st.audit_id:
        audits = audits | PhysicsAudit.objects.filter(pk=st.audit_id).select_related("examiner", "school")
    now = timezone.now()
    returned = 0
    for audit in audits.distinct():
        rows = [adj for adj in audit.grade_adjustments.all()
                if norm_name(adj.student_name) == key or (num and norm_no(adj.seat_number) == num)]
        if not rows:
            continue
        note = (f"⚠ الطالب «{st.name}»" + (f" (رقم الجلوس {st.entered_number})" if st.entered_number else "")
                + f" لم يُعتمد في كشف طلبة مدرسة «{st.school.name if st.school else st.school_name}»: {reason}.\n"
                "حُذفت حالة تعديل درجته من الاستمارة. يرجى اختيار الطالب الصحيح من قائمة طلبة المدرسة "
                "أو تصحيح الاسم ورقم الجلوس، ثم «حفظ وإعادة الإرسال».")
        with transaction.atomic():
            for adj in rows:
                adj.delete()
            PhysicsAudit.objects.filter(pk=audit.pk).update(
                returned_at=now, returned_by=request.user, return_note=note,
                resubmitted_at=None, approved_at=None, approved_by=None,
            )
        add_review(audit, "returned", request.user, note)
        _notify(
            request.user, audit.examiner,
            f"⚠ طالب غير معتمد – أُرجعت استمارة للتعديل: {audit.get_subject_display()} – {st.name}",
            note + f"\n\nالمعلم: {audit.teacher_name}\nالمدرسة: {audit.school.name if audit.school else ''}\n"
                   "تجد الاستمارة في «الاستمارات المرجعة».",
        )
        returned += 1
    try:
        log_action("update", target_type="قائمة الطلبة", target_id=st.pk,
                   description=f"حذف طالب مضاف من استمارة: {st.name} – {st.school_name}: {reason} · أُرجعت {returned} استمارة",
                   team=team_id)
    except Exception:
        pass
    return returned


def _section_key(s):
    sec = s.section or ""
    return (int(sec) if sec.isdigit() else 999, sec, s.name)


@login_required(login_url="/login/")
def school_students(request, team_id):
    from schools.models import School, Student
    from schools import students as S

    from .views import TEAMS

    team = next((t for t in TEAMS if t["id"] == team_id), None)
    if team is None:
        raise Http404("الفريق غير موجود")
    if not can_view_plan(request.user, team_id):
        raise PermissionDenied("كشف الطلبة لأعضاء الفريق والمشرف العام")
    can_edit = can_edit_plan(request.user, team_id)
    m = _member(request.user)
    can_all = request.user.is_superuser or bool(m and m.role == "supervisor")

    schools = list(School.objects.filter(team=team_id).order_by("name"))
    codes = {s.code.strip() for s in schools}

    if request.method == "POST" and request.POST.get("action") == "remove_new":
        if not can_edit:
            raise PermissionDenied("الحذف للمقرر ورئيس الفريق والمشرف العام ومدير النظام")
        st = Student.objects.filter(pk=request.POST.get("id"), source="form", school__team=team_id).select_related("school").first()
        back = request.POST.get("next") or request.path
        if st:
            returned = _return_audits_for_student(request, st, team_id)
            nm = st.name
            st.delete()
            messages.success(
                request,
                f"حُذف «{nm}» من قائمة الطلبة"
                + (f"، وحُذفت حالته وأُرجعت {returned} استمارة للفاحص مع إبلاغه بالبريد." if returned else "."),
            )
        return redirect(back if back.startswith("/") else request.path)

    if request.method == "POST":
        if not can_edit:
            raise PermissionDenied("استيراد كشف الطلبة للمقرر ورئيس الفريق والمشرف العام ومدير النظام")
        f = request.FILES.get("file")
        if not f:
            messages.error(request, "اختر ملف كشف الطلبة (xlsx).")
            return redirect(request.path)
        if f.size > MAX_UPLOAD:
            messages.error(request, "حجم الملف كبير جدًا.")
            return redirect(request.path)
        try:
            found, skipped = S.parse_students(S.read_workbook(f.read()))
        except S.StudentFileError as e:
            messages.error(request, str(e))
            return redirect(request.path)
        except Exception:
            messages.error(request, "تعذّرت قراءة الملف. تأكد أنه ملف Excel بصيغة xlsx وبأعمدة كشف الطلبة.")
            return redirect(request.path)
        scope_all = can_all and request.POST.get("scope") == "all"
        res = S.import_students(found, only_codes=None if scope_all else codes)
        try:
            from .audit import log_action

            log_action("create", target_type="كشف الطلبة", target_id=0,
                       description=f"استيراد {res['imported']} طالبًا" + (" (كل المدارس)" if scope_all else ""), team=team_id)
        except Exception:
            pass
        msg = f"✔ استُورد {res['imported']} طالبًا " + ("لكل المدارس" if scope_all else "لمدارس الفريق") + "."
        if skipped:
            msg += f" تُجوهل {skipped} صفًا غير مكتمل البيانات."
        if res.get("resolved"):
            msg += f" وأصبح {res['resolved']} من الطلبة المضافين من الاستمارات موجودين في الكشف."
        messages.success(request, msg)
        if scope_all and res["unmatched"]:
            messages.warning(request, "مدارس في الملف غير موجودة في النظام: " + " · ".join(
                f"{n} ({c})" for c, n in res["unmatched"].items()))
        return redirect(request.path)

    show_sensitive = can_edit
    team_qs = Student.objects.filter(school__team=team_id)

    if request.GET.get("export") == "xlsx":
        # التصدير متاح لكل أعضاء الفريق؛ البيانات الشخصية الحساسة لا تُصدَّر إلا لمن يحق له رؤيتها
        qs = team_qs
        sid = request.GET.get("school", "")
        if sid.isdigit():
            qs = qs.filter(school_id=int(sid))
        keys = S.KEYS if show_sensitive else [k for k in S.KEYS if k not in S.SENSITIVE]
        data = S.export_xlsx(
            qs.filter(source="file").order_by("school_name", "section", "name"),
            keys=keys,
            added=qs.filter(source="form").order_by("school_name", "name"),
        )
        resp = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = f'attachment; filename="Students_team{team_id}_{S.today_str()}.xlsx"'
        return resp

    # ملخص المدارس
    counts = defaultdict(lambda: {"total": 0, "m": 0, "f": 0, "sections": set(), "new": 0})
    private_ids = set()
    for school_id, gender, section, is_private, source in team_qs.values_list("school_id", "gender", "section", "is_private", "source"):
        if is_private:
            private_ids.add(school_id)
        c = counts[school_id]
        c["total"] += 1
        if source == "form":
            c["new"] += 1
            continue
        c["m" if gender == "ذكر" else "f"] += 1
        if section:
            c["sections"].add(section)
    kind = request.GET.get("type", "")
    cards = []
    for s in schools:
        c = counts.get(s.id, {"total": 0, "m": 0, "f": 0, "sections": set(), "new": 0})
        private = s.id in private_ids or "خاص" in (s.school_type or "")
        if kind == "gov" and private or kind == "private" and not private:
            continue
        cards.append({"school": s, "total": c["total"], "m": c["m"], "f": c["f"], "new": c["new"],
                      "sections": len(c["sections"]), "private": private})
    cards.sort(key=lambda c: (0 if c["new"] else 1, c["school"].name))

    selected = None
    sid = request.GET.get("school", "")
    if sid.isdigit():
        selected = next((s for s in schools if s.id == int(sid)), None)
    q = " ".join(request.GET.get("q", "").split())
    rows = []
    if selected or q:
        qs = team_qs.select_related("school")
        if selected:
            qs = qs.filter(school=selected)
        if q:
            if q.isdigit():
                qs = qs.filter(Q(student_id__startswith=q) | Q(serial_no__startswith=q))
            else:
                for part in q.split():
                    qs = qs.filter(name__icontains=part)
        students = sorted(qs[:3000], key=lambda s: ((s.school.name if s.school else ""), 0 if s.source == "form" else 1) + _section_key(s))
        detail_keys = [k for k in S.KEYS if show_sensitive or k not in S.SENSITIVE]
        for st in students:
            d = st.data or {}
            rows.append({
                "s": st,
                "new": st.source == "form",
                "cells": [st.entered_number if st.source == "form" else st.student_id, st.name, st.section, st.gender, st.track,
                          d.get("Nationality", ""), d.get("RegistrationStatus", "")],
                "details": [(S.LABELS[k], d.get(k, "")) for k in detail_keys if d.get(k, "")],
            })

    total = sum(c["total"] - c["new"] for c in cards)
    return render(request, "dashboard/school_students.html", {
        "team": {"id": team_id, "name": "طلبة المدارس – " + team["name"], "scope": team["scope"]},
        "team_id": team_id,
        "team_name": team["name"],
        "page_title": "طلبة المدارس",
        "cards": cards,
        "total": total,
        "with_students": sum(1 for c in cards if c["total"] - c["new"]),
        "new_total": sum(c["new"] for c in cards),
        "selected": selected,
        "q": q,
        "kind": kind,
        "rows": rows,
        "can_edit": can_edit,
        "can_all": can_all,
        "show_sensitive": show_sensitive,
        "has_full": Student.objects.exclude(data={}).exists(),
        "missing_full": team_qs.filter(source="file", data={}).count(),
    })
