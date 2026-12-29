"""صفحة «معلمو مدارس الفريق»: قائمة المعلمين الخاضعين للفحص وحالة فحصهم."""

from collections import OrderedDict

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .visit_plan import can_edit_plan, can_view_plan

STATUS_LABELS = {
    "all": "الكل",
    "review": "📋 كل ما يحتاج مراجعة",
    "added": "✍️ أُضيفوا من الاستمارات",
    "review_changed": "✏️ بيانات مختلفة",
    "from_db": "📥 أُضيفوا من كشف القاعدة",
    "pending": "لم يُفحص",
    "done": "فُحص",
    "excluded": "غير خاضع للفحص",
}


@login_required(login_url="/login/")
def team_teachers(request, team_id):
    from schools.models import School, TeacherRoster
    from schools.roster import FAMILY_LABELS, audited_keys, family_for_subject, is_audited, review_kind

    from .audit import log_action
    from .views import TEAMS

    team = next((t for t in TEAMS if t["id"] == team_id), None)
    if team is None:
        raise Http404("الفريق غير موجود")
    if not can_view_plan(request.user, team_id):
        raise PermissionDenied("قائمة المعلمين لأعضاء الفريق والمشرف العام")
    can_edit = can_edit_plan(request.user, team_id)

    if request.method == "POST":
        if not can_edit:
            raise PermissionDenied("التعديل للمقرر ورئيس الفريق والمشرف العام")
        action = request.POST.get("action")
        back = request.POST.get("back") or request.path
        if not back.startswith("/"):
            back = request.path
        if action == "add":
            school = get_object_or_404(School, pk=request.POST.get("school"), team=team_id)
            name = request.POST.get("name", "").strip()[:200]
            file_number = request.POST.get("file_number", "").strip()[:30]
            subject = request.POST.get("subject", "").strip()[:100]
            if not (name and file_number and subject):
                messages.error(request, "أدخل اسم المعلم ورقمه الوظيفي ومادته.")
                return redirect(back)
            if TeacherRoster.objects.filter(school=school, file_number=file_number, subject=subject).exists():
                messages.error(request, "هذا المعلم مسجّل مسبقًا لهذه المادة في المدرسة.")
                return redirect(back)
            sections = request.POST.get("sections", "0")
            row = TeacherRoster.objects.create(
                school=school, team=team_id, name=name, file_number=file_number, subject=subject,
                family=family_for_subject(subject), sections=int(sections) if sections.isdigit() else 0,
                source="manual",
            )
            log_action("create", target_type="قائمة المعلمين", target_id=row.pk,
                       description=f"{name} ({file_number}) – {subject} – {school.name}", team=team_id)
            messages.success(request, f"أُضيف «{name}» إلى كشف «{school.name}».")
            return redirect(back)

        if action == "import":
            return _import_roster(request, team_id, back)

        row = get_object_or_404(TeacherRoster, pk=request.POST.get("row"), team=team_id)
        if action in ("approve", "keep"):
            row.pending_review = False
            row.diff_kind = ""
            row.school_values = ""
            row.save(update_fields=["pending_review", "diff_kind", "school_values", "updated_at"])
            if action == "keep":
                log_action("update", target_type="قائمة المعلمين", target_id=row.pk,
                           description=f"إبقاء بيانات القاعدة: {row.name} ({row.file_number}) – {row.school.name}", team=team_id)
                messages.success(request, f"أُبقي «{row.name}» كما في القاعدة.")
                return redirect(back)
            log_action("update", target_type="قائمة المعلمين", target_id=row.pk,
                       description=f"اعتماد معلم مضاف من استمارة: {row.name} ({row.file_number}) – {row.school.name}", team=team_id)
            messages.success(request, f"اعتُمد «{row.name}» في كشف «{row.school.name}».")
            return redirect(back)
        if action == "apply_school":
            import json

            try:
                vals = json.loads(row.school_values or "{}")
            except ValueError:
                vals = {}
            if "name" in vals:
                row.name = vals["name"][:200]
            if "subject" in vals:
                row.subject = vals["subject"][:100]
            if vals.get("family"):
                row.family = vals["family"]
            if "sections" in vals:
                row.sections = int(vals["sections"] or 0)
            row.pending_review, row.diff_kind, row.school_values = False, "", ""
            row.save()
            log_action("update", target_type="قائمة المعلمين", target_id=row.pk,
                       description=f"اعتماد بيانات كشف المدرسة: {row.name} ({row.file_number}) – {row.school.name}: {vals}", team=team_id)
            messages.success(request, f"اعتُمدت بيانات كشف المدرسة لـ«{row.name}».")
            return redirect(back)
        if action == "reject":
            reason = request.POST.get("reason", "").strip()[:180]
            if not reason:
                messages.error(request, "اكتب سبب الرفض.")
                return redirect(back)
            row.pending_review, row.diff_kind, row.school_values = False, "", ""
            row.excluded, row.exclude_reason = True, "مرفوض: " + reason
            row.save(update_fields=["pending_review", "diff_kind", "school_values", "excluded", "exclude_reason", "updated_at"])
            from forms_library.models import PhysicsAudit

            forms_n = PhysicsAudit.objects.filter(school=row.school, teacher_file_number=row.file_number).count()
            kind = "مضاف من كشف القاعدة" if row.from_db_form else "مضاف من استمارة"
            log_action("update", target_type="قائمة المعلمين", target_id=row.pk,
                       description=f"رفض معلم {kind}: {row.name} ({row.file_number}): {reason}", team=team_id)
            messages.success(
                request,
                f"رُفض «{row.name}» ولن يُحسب في كشف المدرسة، ولن يظهر للفاحصين في قائمة الاختيار."
                + (f" له {forms_n} استمارة محفوظة تبقى كما هي، ويمكن فتحها من المتابعة." if forms_n else "")
                + " للتراجع: فلتر «غير خاضع للفحص» ← «إعادة للفحص».",
            )
            return redirect(back)
        if action == "remove":
            # حذف معلم أُضيف من استمارة: يعود للفاحص في «الاستمارات المرجعة» مع تنبيه بأنه لم يُعتمد
            from django.utils import timezone

            from forms_library.models import PhysicsAudit
            from schools.roster import family_for_form

            from .reviews import _notify, add_review

            if not (row.source == "form" or row.from_db_form):
                messages.error(request, "الحذف متاح للمعلمين المضافين من الاستمارات فقط.")
                return redirect(back)
            reason = request.POST.get("reason", "").strip()[:200] or "ليس من معلمي المدرسة"
            note = (f"⚠ المعلم «{row.name}» (الرقم الوظيفي {row.file_number}) لم يُعتمد في كشف معلمي مدرسة «{row.school.name}»: {reason}.\n"
                    "يرجى اختيار المعلم الصحيح من قائمة معلمي المدرسة أو تصحيح الاسم والرقم الوظيفي، ثم «حفظ وإعادة الإرسال».")
            now = timezone.now()
            returned = 0
            for audit in PhysicsAudit.objects.filter(school=row.school, teacher_file_number=row.file_number).select_related("examiner"):
                if row.family and family_for_form(audit.subject) != row.family:
                    continue
                PhysicsAudit.objects.filter(pk=audit.pk).update(
                    returned_at=now, returned_by=request.user, return_note=note,
                    resubmitted_at=None, approved_at=None, approved_by=None,
                )
                add_review(audit, "returned", request.user, note)
                _notify(
                    request.user, audit.examiner,
                    f"⚠ معلم غير معتمد – أُرجعت استمارة للتعديل: {audit.get_subject_display()} – {row.name}",
                    note + f"\n\nالمدرسة: {row.school.name}\nتجد الاستمارة في «الاستمارات المرجعة».",
                )
                returned += 1
            # يُخفى من الكشف ومن قائمة الاختيار في الاستمارات حتى لا يُضاف مرة أخرى
            row.reserve, row.excluded = True, True
            row.from_db_form, row.pending_review = False, False
            row.exclude_reason = "حُذف من كشف المدرسة: " + reason
            row.save(update_fields=["reserve", "excluded", "from_db_form", "pending_review", "exclude_reason", "updated_at"])
            log_action("update", target_type="قائمة المعلمين", target_id=row.pk,
                       description=f"حذف معلم مضاف من استمارة: {row.name} ({row.file_number}) – {row.school.name}: {reason} · أُرجعت {returned} استمارة",
                       team=team_id)
            messages.success(
                request,
                f"حُذف «{row.name}» من كشف المدرسة"
                + (f"، وأُرجعت {returned} استمارة للفاحص مع تنبيه بأن المعلم لم يُعتمد." if returned else "."),
            )
            return redirect(back)
        if action == "merge":
            from forms_library.models import PhysicsAudit
            from schools.roster import family_for_form

            target = get_object_or_404(TeacherRoster, pk=request.POST.get("target"), school=row.school)
            if target.pk == row.pk:
                return redirect(back)
            changed = 0
            for audit in PhysicsAudit.objects.filter(school=row.school, teacher_file_number=row.file_number):
                if row.family and family_for_form(audit.subject) != row.family:
                    continue
                PhysicsAudit.objects.filter(pk=audit.pk).update(
                    teacher_file_number=target.file_number, teacher_name=target.name
                )
                changed += 1
            log_action("update", target_type="قائمة المعلمين", target_id=target.pk,
                       description=(f"دمج «{row.name} ({row.file_number})» مع «{target.name} ({target.file_number})» "
                                    f"– {row.school.name} · صُحّحت {changed} استمارة"), team=team_id)
            row.delete()
            messages.success(request, f"دُمج المعلم مع «{target.name}» وصُحّح الاسم والرقم في {changed} استمارة.")
            return redirect(back)
        if action == "exclude":
            reason = request.POST.get("reason", "").strip()[:200]
            if not reason:
                messages.error(request, "اكتب سبب استبعاد المعلم من الفحص.")
                return redirect(back)
            row.excluded, row.exclude_reason = True, reason
            row.pending_review, row.diff_kind, row.school_values = False, "", ""
            row.save(update_fields=["excluded", "exclude_reason", "pending_review", "diff_kind", "school_values", "updated_at"])
            log_action("update", target_type="قائمة المعلمين", target_id=row.pk,
                       description=f"استبعاد {row.name}: {reason}", team=team_id)
            messages.success(request, f"عُلّم «{row.name}» غير خاضع للفحص.")
        elif action == "toggle_approved":
            from django.utils import timezone

            from forms_library.models import PhysicsAudit

            row.not_approved = not row.not_approved
            row.save(update_fields=["not_approved", "updated_at"])
            # ربط الحالة باستمارات المعلم في المدرسة
            forms = PhysicsAudit.objects.filter(school=row.school, teacher_file_number=row.file_number)
            if row.not_approved:
                n = forms.filter(teacher_refused_at__isnull=True).update(
                    teacher_refused_at=timezone.now(), teacher_refused_by=request.user, approved_at=None, approved_by=None)
                messages.warning(request, f"✖ «{row.name}» غير موافق عليه: لا تُعتمد استماراته"
                                          + (f"، وسُجّلت عبارة «المعلم غير موافق عليه» في {n} استمارة له" if n else "") + ".")
            else:
                n = forms.filter(teacher_refused_at__isnull=False).update(teacher_refused_at=None, teacher_refused_by=None)
                messages.success(request, f"✔ «{row.name}» موافق عليه"
                                          + (f"، وأُزيلت عبارة «المعلم غير موافق عليه» من {n} استمارة وعادت لانتظار الاعتماد" if n else "") + ".")
            log_action("update", target_type="قائمة المعلمين", target_id=row.pk,
                       description=f"{row.name}: {'غير موافق عليه' if row.not_approved else 'موافق عليه'}", team=team_id)
        elif action == "include":
            row.excluded, row.exclude_reason = False, ""
            row.save(update_fields=["excluded", "exclude_reason", "updated_at"])
            log_action("update", target_type="قائمة المعلمين", target_id=row.pk,
                       description=f"إعادة {row.name} للفحص", team=team_id)
            messages.success(request, f"أُعيد «{row.name}» إلى قائمة الفحص.")
        elif action == "delete" and row.source == "manual":
            log_action("delete", target_type="قائمة المعلمين", target_id=row.pk,
                       description=f"{row.name} ({row.file_number}) – {row.school.name}", team=team_id)
            row.delete()
            messages.success(request, "حُذف المعلم المضاف يدويًا.")
        return redirect(back)

    # ---------- العرض ----------
    school_f = request.GET.get("school", "")
    family_f = request.GET.get("family", "")
    status_f = request.GET.get("status", "all")
    if status_f not in STATUS_LABELS:
        status_f = "all"
    q = request.GET.get("q", "").strip()

    # البطاقة تعرض كشوف المدارس فقط؛ معلمو «القاعدة فقط» متاحون في الاستمارات حتى يُختاروا
    rows = list(TeacherRoster.objects.filter(team=team_id, reserve=False).select_related("school", "added_by", "added_from").order_by("school__name", "subject", "name"))
    keys, files = audited_keys(team_id)

    plan_dates = {}
    try:
        from schools.models import SchoolVisit

        plan_dates = dict(SchoolVisit.objects.filter(team=team_id).values_list("school_id", "visit_date"))
    except Exception:
        pass

    if request.GET.get("export") == "csv":
        return _export_roster(team, [r for r in rows if not school_f or str(r.school_id) == school_f], keys, files)

    totals = {"total": 0, "done": 0, "excluded": 0, "no_form": 0}
    schools = OrderedDict()
    families = {}
    # معلم سُلّمت له استمارة بمادة غير مادته في الكشف يُحسب مفحوصًا مرة واحدة
    # (بالحساب نفسه في بطاقة الفريق وتقرير المدرسة: schools.roster.coverage_by_school)
    from schools.roster import norm_file

    matched = {(r.school_id, norm_file(r.file_number)) for r in rows
               if not r.excluded and r.family and is_audited(r, keys, files)}
    counted_other = set()
    for r in rows:
        r.audited = is_audited(r, keys, files)
        k = (r.school_id, norm_file(r.file_number))
        if (not r.audited and not r.excluded and r.family and k in files
                and k not in matched and k not in counted_other):
            counted_other.add(k)
            r.audited = True
        r.rkind = review_kind(r)
        r.review = bool(r.rkind)
        r.db_reject = r.from_db_form and not r.excluded and not r.review
        r.removable = (r.source == "form" or r.from_db_form) and not r.excluded
        # بيانات قاعدة البيانات المختلفة عن كشف المدرسة (تظهر عند الضغط على اسم المعلم)
        r.db_info = []
        if r.db_values:
            import json as _json

            try:
                dbv = _json.loads(r.db_values)
            except ValueError:
                dbv = {}
            labels = {"name": "الاسم", "subject": "المادة", "sections": "الشعب",
                      "appointment_year": "عام التعيين", "specialization": "التخصص"}
            r.db_info = [(labels[k], dbv[k]) for k in labels if k in dbv and str(dbv[k]).strip()]
        r.school_diff = {}
        if r.rkind == "changed" and r.school_values:
            try:
                import json

                r.school_diff = json.loads(r.school_values)
            except ValueError:
                pass
        if r.excluded:
            r.status = "excluded"
        elif not r.family:
            r.status = "no_form"
        else:
            r.status = "done" if r.audited else "pending"
        if r.family:
            families[r.family] = FAMILY_LABELS.get(r.family, r.subject)

        s = schools.get(r.school_id)
        if s is None:
            s = schools[r.school_id] = {
                "school": r.school, "rows": [], "total": 0, "done": 0, "excluded": 0,
                "visit_date": plan_dates.get(r.school_id),
            }
        if r.status == "excluded":
            s["excluded"] += 1; totals["excluded"] += 1
        elif r.status == "no_form":
            totals["no_form"] += 1
        else:
            s["total"] += 1; totals["total"] += 1
            if r.audited:
                s["done"] += 1; totals["done"] += 1

        if school_f and str(r.school_id) != school_f:
            continue
        if family_f and r.family != family_f:
            continue
        if status_f == "review" and not r.review:
            continue
        if status_f.startswith("review_") and r.rkind != status_f[7:]:
            continue
        if status_f == "pending" and r.status != "pending":
            continue
        if status_f == "done" and r.status != "done":
            continue
        if status_f == "excluded" and r.status != "excluded":
            continue
        if status_f == "from_db" and not (r.from_db_form and not r.excluded):
            continue
        if status_f == "added" and not ((r.source == "form" or r.from_db_form) and not r.excluded):
            continue
        if q and q not in r.name and q not in r.file_number:
            continue
        s["rows"].append(r)

    # ملاحظات التحقق للمعلمين المضافين من الاستمارات
    from schools.roster import review_hints

    by_school_rows = {}
    for r in rows:
        by_school_rows.setdefault(r.school_id, []).append(r)
    other_schools = {}
    for r in rows:
        if not r.pending_review:
            other_schools.setdefault(r.file_number, set()).add((r.school_id, r.school.name))
    review_total = 0
    for s in schools.values():
        s["review"] = 0
    for r in rows:
        if not r.review:
            continue
        review_total += 1
        if r.rkind not in ("form", "new"):
            schools[r.school_id]["review"] += 1
            continue
        schools[r.school_id]["review"] += 1
        elsewhere = {r.file_number: [n for sid, n in other_schools.get(r.file_number, ()) if sid != r.school_id]}
        r.hints = review_hints(r, by_school_rows.get(r.school_id, []), elsewhere)
        mates = [o for o in by_school_rows.get(r.school_id, []) if o.pk != r.pk and not o.pending_review]
        mates.sort(key=lambda o: (o.family != r.family, o.name))
        r.merge_options = mates
    totals["review"] = review_total
    # ملاحظات تظهر لرئيس الفريق والمقرر عند الضغط على اسم المعلم
    for r in rows:
        if not getattr(r, "hints", None) and (r.source == "form" or r.from_db_form) and not r.excluded:
            elsewhere = {r.file_number: [n for sid, n in other_schools.get(r.file_number, ()) if sid != r.school_id]}
            r.hints = review_hints(r, by_school_rows.get(r.school_id, []), elsewhere)
        r.notes_n = len(r.db_info) + len(getattr(r, "hints", None) or []) + (
            1 if (r.from_db_form or r.source in ("form", "manual")) else 0)

    from schools.roster import name_similarity

    def _nv(v):
        return " ".join(str(v or "").replace("ى", "ي").replace("ة", "ه").replace("أ", "ا").replace("إ", "ا").split())

    # مصدر اسم المعلم، وتنبيهات التعارض مع استمارات الفحص (تظهر بالضغط على اسم المعلم)
    from forms_library.models import PhysicsAudit
    from members.models import MemberAccess as _MA
    from schools.roster import FAMILY_LABELS, family_for_form

    ex_names = dict(_MA.objects.filter(member__team=team_id).values_list("user_id", "member__name"))
    def _nf(v):
        v = str(v or "").strip()
        return (v[:-2] if v.endswith(".0") else v).lstrip("0")

    fams = {}
    for r in rows:
        fams.setdefault((r.school_id, _nf(r.file_number)), set()).add(r.family)
    by_teacher = {}
    for a in (PhysicsAudit.objects.filter(team=team_id).exclude(teacher_file_number="")
              .only("id", "school_id", "teacher_file_number", "subject", "examiner_id", "visit_date", "updated_at",
                    "teacher_name", "appointment_year", "teacher_specialization",
                    "approved_at", "returned_at", "resubmitted_at", "teacher_refused_at")):
        by_teacher.setdefault((a.school_id, _nf(a.teacher_file_number)), []).append(a)
    # حالة استمارة المعلم: معتمدة، أو مُرجعة للفاحص، أو بانتظار الاعتماد
    for r in rows:
        r.audit_state = ""
        allf = by_teacher.get((r.school_id, _nf(r.file_number)), [])
        mine = [a for a in allf if not r.family or family_for_form(a.subject) == r.family]
        # استمارة بمادة مختلفة عن مادته في الكشف: تُعرض حالتها أيضًا (مع تنبيه «مادة مختلفة»)
        if not mine and not r.excluded:
            mine = allf
        if mine:
            if any(a.teacher_refused_at for a in mine):
                r.audit_state = "refused"
            elif any(a.approved_at for a in mine):
                r.audit_state = "approved"
            elif any(a.returned_at and not a.resubmitted_at for a in mine):
                r.audit_state = "returned"
            else:
                r.audit_state = "waiting"
    # أرقام موجودة سابقًا في الكشفين (أي مدرسة، ومنها كشف القاعدة)
    from schools.models import TeacherRoster as _TR

    form_files = {_nf(r.file_number) for r in rows if r.source == "form"}
    known_elsewhere = {}
    if form_files:
        for o in _TR.objects.exclude(source="form").select_related("school").only("file_number", "name", "subject", "school__name"):
            f = _nf(o.file_number)
            if f in form_files and f not in known_elsewhere:
                known_elsewhere[f] = o
    flagged = set()
    for r in rows:
        if r.from_db_form:
            r.src_key, r.src_label = "dbform", "قاعدة البيانات · عبر استمارة"
        elif r.source == "form":
            r.src_key, r.src_label = "form", "معلم غير موجود بالكشفين"
        elif r.source == "manual":
            r.src_key, r.src_label = "manual", "إضافة يدوية"
        elif r.source == "school" or r.in_school_list:
            r.src_key, r.src_label = "school", "كشف المدرسة"
        else:
            r.src_key, r.src_label = "db", "قاعدة البيانات"
        r.alerts = []
        key = (r.school_id, _nf(r.file_number))
        if not r.excluded and key not in flagged:
            wrong = [a for a in by_teacher.get(key, []) if family_for_form(a.subject) not in fams.get(key, set())]
            if wrong:
                flagged.add(key)
                for a in wrong:
                    r.alerts.append({
                        "kind": "sub",
                        "text": f"استمارة فحص بمادة «{a.get_subject_display()}» بينما مادته في الكشف «{r.subject}». "
                                "تأكد من المادة المختارة في الاستمارة أو من بيانات المعلم.",
                        "who": ex_names.get(a.examiner_id, ""),
                        "date": a.visit_date or a.updated_at,
                        "audit_id": a.id, "subject": a.subject, "examiner_id": a.examiner_id,
                    })
        if r.from_db_form and not r.excluded:
            r.alerts.append({"kind": "db", "text": "هذا المعلم من كشف قاعدة البيانات وليس في كشف المدرسة، "
                             "وأُضيف تلقائيًا عند اختياره في استمارة الفحص."})
        elif r.source == "form" and not r.excluded and _nf(r.file_number) in known_elsewhere:
            o = known_elsewhere[_nf(r.file_number)]
            r.alerts.append({"kind": "sub", "text": f"الرقم الوظيفي موجود في كشف «{o.school.name}» باسم «{o.name}» ({o.subject}). "
                             "تحقق هل نُقل المعلم أو أن الرقم مكتوب خطأ."})
            r.known_elsewhere = True
        elif r.source == "form" and not r.excluded:
            r.alerts.append({"kind": "bad", "text": "هذا المعلم غير موجود في كشف المدرسة ولا في قاعدة البيانات، "
                             "وأُضيف تلقائيًا من استمارة الفحص. تحقق من الاسم والرقم الوظيفي."})
        # اختاره الفاحص من القائمة لكنه غيّر بعض بياناته في الاستمارة (الاسم/عام التعيين/التخصص)
        r.changed_in_form = False
        if not r.excluded and r.source != "form":
            for a in by_teacher.get(key, []):
                if family_for_form(a.subject) != r.family:
                    continue
                diffs = []
                if (a.teacher_name or "").strip() and name_similarity(a.teacher_name, r.name) < 0.85:
                    diffs.append(f"الاسم «{a.teacher_name.strip()}» بدل «{r.name}»")
                if (a.appointment_year or "").strip() and r.appointment_year and _nv(a.appointment_year) != _nv(r.appointment_year):
                    diffs.append(f"عام التعيين «{a.appointment_year.strip()}» بدل «{r.appointment_year}»")
                if (a.teacher_specialization or "").strip() and r.specialization and _nv(a.teacher_specialization) != _nv(r.specialization):
                    diffs.append(f"التخصص «{a.teacher_specialization.strip()}» بدل «{r.specialization}»")
                if diffs:
                    r.changed_in_form = True
                    r.alerts.append({
                        "kind": "chg",
                        "text": "غيّر الفاحص في الاستمارة بيانات المعلم عن " + ("كشف المدرسة" if r.src_key == "school" else "قاعدة البيانات")
                                + ": " + "، ".join(diffs) + ".",
                        "who": ex_names.get(a.examiner_id, ""),
                        "date": a.visit_date or a.updated_at,
                        "audit_id": a.id, "subject": a.subject, "examiner_id": a.examiner_id,
                    })
        if r.changed_in_form and r.src_key in ("school", "db"):
            r.src_label = "تغيير بيانات كشف المدرسة" if r.src_key == "school" else "تغيير بيانات القاعدة"
            r.src_key = "chg"
        # الأحمر فقط لمن أُضيف يدويًا وليس له وجود سابق في الكشفين
        r.danger = r.source == "form" and not r.excluded and not getattr(r, "known_elsewhere", False)
        kinds = {x["kind"] for x in r.alerts}
        r.warn_kind = "" if r.danger else ("sub" if "sub" in kinds else "chg" if "chg" in kinds else "")
        r.warn = bool(r.warn_kind)
        r.notes_n += len(r.alerts)

    # البطاقة الخارجية للمدرسة: حمراء (دون وميض) عند وجود معلم أُضيف يدويًا من استمارة
    for sid, sch in schools.items():
        sch["manual"] = sum(1 for x in sch["rows"] if getattr(x, "danger", False))

    adders = {r.added_by_id for r in rows if r.added_by_id}
    if adders:
        from members.models import MemberAccess

        names = dict(MemberAccess.objects.filter(user_id__in=adders).values_list("user_id", "member__name"))
        for r in rows:
            if r.added_by_id:
                r.added_by_name = names.get(r.added_by_id) or r.added_by.get_username()

    # تنظيم المعلمين: ما يحتاج مراجعة أولًا، ثم حسب المادة، ثم الاسم
    for s in schools.values():
        groups = {}
        for x in s["rows"]:
            if x.excluded:
                x.group = "⊘ غير خاضعين للفحص"
            elif not x.family:
                x.group = "مواد بلا استمارة فحص"
            else:
                x.group = "👥 معلمو المدرسة"
            g = groups.setdefault(x.group, {"n": 0, "done": 0})
            g["n"] += 1
            if x.status == "done":
                g["done"] += 1
        for x in s["rows"]:
            x.gn = groups[x.group]["n"]
            x.gdone = groups[x.group]["done"]
        order = {"👥 معلمو المدرسة": 1, "مواد بلا استمارة فحص": 2, "⊘ غير خاضعين للفحص": 3}
        # الترتيب: المضافون يدويًا، ثم المفحوصون ولديهم ملاحظات وتنبيهات، ثم المفحوصون دون ملاحظات،
        # ثم من لم يُفحصوا بعد؛ وداخل كل فئة حسب المادة ثم الاسم
        def _rank(x):
            if x.source == "form":
                return 0
            if x.status == "done" or getattr(x, "audit_state", ""):
                return 1 if (getattr(x, "alerts", None) or getattr(x, "hints", None) or x.db_info) else 2
            return 3

        s["rows"].sort(key=lambda x: (order.get(x.group, 9), _rank(x),
                                      FAMILY_LABELS.get(x.family, x.subject), x.name))
        s["pct"] = round(s["done"] / s["total"] * 100) if s["total"] else 0
    totals["remaining"] = totals["total"] - totals["done"]
    totals["pct"] = round(totals["done"] / totals["total"] * 100) if totals["total"] else 0

    visible = [s for s in schools.values() if s["rows"]]
    subject_chart = _subject_chart([r for r in rows if not school_f or str(r.school_id) == school_f])
    filtering = bool(school_f or family_f or q or status_f != "all")

    # ممثلو المدارس (الأول والثاني)
    from schools.models import SchoolRepresentative

    reps = {}
    for rp in SchoolRepresentative.objects.filter(school__team=team_id).order_by("school_id", "order", "id"):
        reps.setdefault(rp.school_id, []).append(rp)
    for s in schools.values():
        s["reps"] = reps.get(s["school"].id, [])

    team_schools = list(School.objects.filter(team=team_id).order_by("name"))
    schools_without = [s for s in team_schools if s.id not in schools]

    rc = __import__("schools.roster", fromlist=["x"]).review_counts(team_id) if can_edit else None
    review_chips = [dict(g, n=rc["counts"].get(g["kind"], 0)) for g in REVIEW_GUIDE if rc and rc["counts"].get(g["kind"])]
    return render(request, "dashboard/team_teachers.html", {
        "team": {"id": team_id, "name": team["name"], "scope": team["scope"]},
        "id_label": __import__("schools.roster", fromlist=["x"]).id_label(team_id),
        "team_id": team_id,
        "page_title": "معلمو مدارس الفريق",
        "can_edit": can_edit,
        "totals": totals,
        "schools": visible,
        "all_schools": list(schools.values()),
        "schools_without": schools_without,
        "team_schools": team_schools,
        "all_families": sorted(FAMILY_LABELS.items(), key=lambda kv: kv[1]),
        "families": sorted(families.items(), key=lambda kv: kv[1]),
        "status_labels": STATUS_LABELS,
        "f": {"school": school_f, "family": family_f, "status": status_f, "q": q},
        "filtering": filtering,
        "shown": sum(len(s["rows"]) for s in visible),
        "full_path": request.get_full_path(),
        "sel_school": next((s for s in schools.values() if str(s["school"].id) == school_f), None),
        "status_label": STATUS_LABELS.get(status_f, ""),
        "simple_statuses": [(k, STATUS_LABELS[k]) for k in ("all", "pending", "done", "excluded")]
        + ([("added", STATUS_LABELS["added"])] if can_edit else []),
        "rc": rc,
        "review_chips": review_chips,
        "active_guide": next((g for g in REVIEW_GUIDE if status_f == "review_" + g["kind"]), None),
        "chart": subject_chart,
    })


REVIEW_GUIDE = [
    {
        "kind": "form", "icon": "✍️", "title": "أُضيفوا يدويًا من الاستمارات",
        "means": "كتب الفاحص في الاستمارة معلمًا غير موجود في كشف المدرسة ولا في كشف القاعدة. أُضيف للكشف ويُحسب، لكنه يحتاج لاعتمادك.",
        "todo": "اعتمده إن كان من معلمي المدرسة، أو ادمجه مع معلم موجود إن كان الاسم أو الرقم خطأ، أو ارفضه.",
    },
    {
        "kind": "changed", "icon": "✏️", "title": "بيانات مختلفة بين الكشفين",
        "means": "المعلم نفسه لكن المادة أو عدد الشعب أو الاسم مختلف بين كشف المدرسة والقاعدة.",
        "todo": "اعتمد بيانات المدرسة أو أبقِ بيانات القاعدة.",
    },
]


@login_required(login_url="/login/")
def roster_review(request, team_id):
    """دُمجت المراجعة في صفحة «معلمو مدارس الفريق»."""
    return redirect(reverse("team_teachers", args=[team_id]) + "?status=review")


# ---------------------------------------------------------------- إحصاء وتصدير واستيراد

def _subject_label(r):
    from schools.roster import FAMILY_LABELS

    return FAMILY_LABELS.get(r.family) or " ".join((r.subject or "غير محددة").split())


def _subject_chart(rows):
    """عدد المعلمين في كل مادة (المفحوصون والباقون) للمخطط أعلى الصفحة."""
    groups = {}
    for r in rows:
        if r.excluded:
            continue
        g = groups.setdefault(_subject_label(r), {"name": _subject_label(r), "n": 0, "done": 0})
        g["n"] += 1
        if getattr(r, "status", "") == "done":
            g["done"] += 1
    items = sorted(groups.values(), key=lambda g: (-g["n"], g["name"]))
    total = sum(g["n"] for g in items)
    top = max((g["n"] for g in items), default=0)
    for g in items:
        g["w"] = round(g["n"] * 100 / top) if top else 0
        g["dw"] = round(g["done"] * 100 / top) if top else 0
    return {
        "total": total,
        "excluded": sum(1 for r in rows if r.excluded),
        "subjects": len(items),
        "schools": len({r.school_id for r in rows}),
        "items": items,
    }


EXPORT_HEAD = ["المدرسة", "رمز المدرسة", "المعلم", "الرقم الوظيفي", "المادة", "التخصص", "عام التعيين",
               "عدد الشعب", "أسماء الشعب", "المصدر", "الحالة"]


def _export_roster(team, rows, keys, files):
    """تصدير CSV (يفتح في Excel) بنفس أعمدة الاستيراد."""
    import csv
    import io
    from urllib.parse import quote

    from django.http import HttpResponse
    from django.utils import timezone

    from schools.roster import is_audited

    buf = io.StringIO()
    w = csv.writer(buf)
    from schools.roster import id_label
    w.writerow([id_label(team) if h == "الرقم الوظيفي" else h for h in EXPORT_HEAD])
    for r in sorted(rows, key=lambda r: (r.school.name, _subject_label(r), r.name)):
        if r.excluded:
            st = "غير خاضع للفحص" + (f" ({r.exclude_reason})" if r.exclude_reason else "")
        elif not r.family:
            st = "مادة بلا استمارة"
        else:
            st = "فُحص" if is_audited(r, keys, files) else "لم يُفحص"
        w.writerow([r.school.name, r.school.code, r.name, r.file_number, r.subject, r.specialization,
                    r.appointment_year, r.sections or "", r.section_names, r.get_source_display(), st])
    schools = {r.school_id for r in rows}
    label = rows[0].school.name if len(schools) == 1 and rows else team["name"]
    name = f"معلمو المدارس – {label} – {timezone.localdate():%Y-%m-%d}.csv"
    resp = HttpResponse("\ufeff" + buf.getvalue(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(name)}"
    return resp


IMPORT_COLS = {
    "school_code": ("رمز المدرسة", "رمز المدرسه", "schoolcode", "code"),
    "school_name": ("المدرسة", "المدرسه", "اسم المدرسة", "school"),
    "name": ("المعلم", "اسم المعلم", "الاسم", "name"),
    "file_number": ("الرقم الوظيفي", "الرقم الوظيفي / المدني", "الرقم المدني", "file number", "filenumber"),
    "subject": ("المادة", "الماده", "subject"),
    "specialization": ("التخصص", "specialization"),
    "appointment_year": ("عام التعيين", "سنة التعيين", "appointment year"),
    "sections": ("عدد الشعب", "sections"),
    "section_names": ("أسماء الشعب", "الشعب", "الشعبة", "section names"),
}


def _import_roster(request, team_id, back):
    """استيراد كشف معلمين (CSV أو Excel): يضيف الجدد ويحدّث بيانات الموجودين، ولا يحذف أحدًا."""
    import os

    from django.db import transaction

    from schools.models import School, TeacherRoster
    from schools.roster import _norm, family_for_subject, norm_file

    from .audit import log_action
    from .marks_register import iter_rows, save_upload

    up = request.FILES.get("file")
    if not up or not (up.name or "").lower().endswith((".csv", ".xlsx", ".xlsm", ".txt")):
        messages.error(request, "اختر ملف CSV أو Excel (xlsx) بأعمدة: المعلم، الرقم الوظيفي، المادة… (يمكنك تصدير الكشف واستخدامه نموذجًا).")
        return redirect(back)
    default_school = None
    if request.POST.get("school"):
        default_school = School.objects.filter(pk=request.POST.get("school"), team=team_id).first()
    team_schools = list(School.objects.filter(team=team_id))
    by_code = {str(s.code).strip().lstrip("0"): s for s in team_schools if s.code}
    by_name = {_norm(s.name): s for s in team_schools}

    path = save_upload(up)
    added = updated = same = 0
    skipped = []
    try:
        cols = None
        for line_no, r in enumerate(iter_rows(path), start=1):
            cells = [" ".join(str(c or "").split()) for c in r]
            if cols is None:
                norm = [_norm(c).lower() for c in cells]
                found = {}
                for field, keys in IMPORT_COLS.items():
                    for k in keys:
                        kk = _norm(k).lower()
                        if kk in norm and field not in found and norm.index(kk) not in found.values():
                            found[field] = norm.index(kk)
                            break
                if {"name", "file_number", "subject"} <= set(found):
                    cols = found
                continue
            if not any(cells):
                continue

            def g(f):
                i = cols.get(f)
                v = cells[i] if i is not None and i < len(cells) else ""
                return v[:-2] if f in ("file_number", "school_code", "sections") and v.endswith(".0") else v

            name, fnum, subject = g("name"), g("file_number"), g("subject")
            school = by_code.get(g("school_code").lstrip("0")) or by_name.get(_norm(g("school_name"))) or default_school
            if not (name and fnum and subject):
                continue
            if school is None:
                skipped.append(f"سطر {line_no}: مدرسة غير معروفة ({g('school_code') or g('school_name') or '—'})")
                continue
            secs = g("sections")
            fields = {
                "name": name[:200], "specialization": g("specialization")[:100],
                "appointment_year": g("appointment_year")[:10], "section_names": g("section_names")[:200],
            }
            match = None
            fam = family_for_subject(subject)
            cands = [x for x in TeacherRoster.objects.filter(school=school) if norm_file(x.file_number) == norm_file(fnum)]
            match = next((x for x in cands if _norm(x.subject) == _norm(subject)), None) or \
                next((x for x in cands if fam and x.family == fam), None)
            with transaction.atomic():
                if match is None:
                    TeacherRoster.objects.create(
                        school=school, team=team_id, file_number=fnum[:30], subject=subject[:100], family=fam,
                        sections=int(secs) if secs.isdigit() else 0, source="school", in_school_list=True,
                        added_by=request.user, **fields,
                    )
                    added += 1
                else:
                    changed = []
                    for k, v in fields.items():
                        if v and getattr(match, k) != v:
                            setattr(match, k, v)
                            changed.append(k)
                    if secs.isdigit() and int(secs) != match.sections:
                        match.sections = int(secs)
                        changed.append("sections")
                    if match.reserve:  # كان في القاعدة فقط: صار ضمن كشف المدرسة
                        match.reserve, match.in_school_list = False, True
                        changed += ["reserve", "in_school_list"]
                    if changed:
                        match.save(update_fields=list(set(changed)) + ["updated_at"])
                        updated += 1
                    else:
                        same += 1
        if cols is None:
            messages.error(request, "لم أجد في الملف أعمدة «المعلم» و«الرقم الوظيفي» و«المادة». صدّر الكشف واستخدمه نموذجًا.")
            return redirect(back)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    log_action("update", target_type="قائمة المعلمين", target_id="",
               description=f"استيراد كشف معلمين «{up.name}»: أُضيف {added}، حُدّث {updated}، دون تغيير {same}", team=team_id)
    msg = f"✔ استيراد «{up.name}»: أُضيف {added} معلمًا، وحُدّثت بيانات {updated}، وبقي {same} دون تغيير."
    if skipped:
        msg += f" تُجوهل {len(skipped)} سطرًا: " + "؛ ".join(skipped[:5]) + ("…" if len(skipped) > 5 else "")
    (messages.warning if skipped else messages.success)(request, msg)
    return redirect(back)
