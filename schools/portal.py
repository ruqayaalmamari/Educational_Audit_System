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

from .models import BookingChange, BookingWindow, School, SchoolDataSubmission, SchoolRepresentative, SchoolVisit, TeacherRoster
from .roster import BILINGUAL_EN, CIVIL_TEAMS, FAMILY_LABELS, family_for_subject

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


ICT_LABEL = "تقنية المعلومات وتكنولوجيا الاتصالات (ICT)"
# أسماء المواد كما تظهر للمدارس في قائمة الاختيار
PORTAL_LABELS = {
    "social_studies": "الدراسات الاجتماعية (هذا وطني)",
    "history": "العالم من حولي",
    "geography": "الجغرافيا والتقنيات الحديثة",
    "english_core": "English Core",
    "english_elective": "English Electives",
}


def canonical_subject(text):
    """اسم موحّد للمادة: يُحذف «أحادي»، وتبقى «ثنائي» مادة مستقلة، وتُوحَّد الصيغ المتعددة."""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    fam = family_for_subject(text)
    if not fam:
        return text
    if fam in BILINGUAL_EN and ("ثنائي" in text or text in BILINGUAL_EN.values() or text == "English Language"):
        return BILINGUAL_EN[fam]  # «الكيمياء ثنائي» ← Chemistry
    return ICT_LABEL if fam == "ict" else PORTAL_LABELS.get(fam) or FAMILY_LABELS.get(fam, text)


def subject_options():
    """المواد التي لها استمارة فحص، بأسماء موحّدة دون تكرار."""
    names = {canonical_subject(n) for n in FAMILY_LABELS.values()} | {ICT_LABEL}
    for s in TeacherRoster.objects.values_list("subject", flat=True).distinct():
        if s and family_for_subject(s):
            names.add(canonical_subject(s))
    return sorted(n for n in names if family_for_subject(n))


def _portal_ctx(**kw):
    base = {"schools": _schools(), "window": BookingWindow.current()}
    base.update(kw)
    return base


# ---------------------------------------------------------------- الصفحة الرئيسية
def portal_home(request):
    return render(request, "dashboard/school_portal/home.html", _portal_ctx(active="home"))


# ---------------------------------------------------------------- 1) بيانات المعلمين والممثلين
ICT_SUBJECT = "تقنية المعلومات وتكنولوجيا الاتصالات (ICT)"
PHONE_RE = re.compile(r"^\d{8}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_LETTER_NUM = {chr(65 + i): i + 1 for i in range(26)}
_LETTER_NUM.update({"أ": 1, "ا": 1, "إ": 1, "آ": 1, "ب": 2, "ج": 3, "د": 4, "ه": 5, "ـ": ""})


def clean_sections(v):
    """أرقام شعب الصف الثاني عشر فقط، بالأرقام العربية (1، 2، 3) ودون رقم الصف.
    أمثلة: «12.2، 12.، 3» ← 2، 3 · «١٢-٥ ١١-٣ ٤» ← 4، 5 · «مجموعة ٢و٣» ← مج2، مج3 · «المجموعة (٤-٦)» ← مج4، مج5، مج6 («مج» = مجموعة)."""
    t = str(v or "").translate(_AR_DIGITS)
    # المجموعات: «مجموعة 2 و3» أو «المجموعة (4-6)» أو «مج5» ← مج2، مج3 … («مج» = مجموعة)
    groups = []

    def grp(m):
        nums = re.findall(r"\d{1,2}", m.group(1))
        keep, rest = [], ""
        for k, n in enumerate(nums):
            if n == "12" and (k or len(nums) > 1):  # «و12 (4)» بداية شعبة جديدة لا مجموعة
                rest = m.group(1)[m.group(1).find("12", m.group(1).find(nums[k - 1]) + len(nums[k - 1]) if k else 0):]
                break
            keep.append(int(n))
        r = re.fullmatch(r"\D*(\d{1,2})\s*-\s*(\d{1,2})\D*", m.group(1))
        if r and int(r.group(1)) < int(r.group(2)) <= int(r.group(1)) + 8:
            keep = list(range(int(r.group(1)), int(r.group(2)) + 1))
        for n in keep:
            if 0 < n < 100 and n not in groups:
                groups.append(n)
        return " " + rest + " "
    t = re.sub(r"(?:ال)?مجموع(?:[ةه]|ات)?\s*[:\-]?\s*((?:[\s()\-/،,و]*\d{1,2})+(?:\s*\))?)", grp, t)
    t = re.sub(r"مج\s*(\d{1,2})(?!\d)", grp, t)  # الصيغة المختصرة «مج5»: رقم واحد
    # الشعب المكتوبة بحروف ← أرقام: A/أ = 1، B/ب = 2، C/ج = 3 …
    t = re.sub(r"(?<![A-Za-z\u0621-\u064A])([A-Za-z]|[أاإآبجدهـ])(?![A-Za-z\u0621-\u064A])",
               lambda m: f" {_LETTER_NUM.get(m.group(1).upper(), '')} ", t)
    out = []

    def add(n):
        n = int(n)
        if 0 < n < 100 and n not in out:
            out.append(n)

    # صف/شعبة: 12/2، 12.2، 12-2، 12 (4) ← الشعبة؛ وشعب الصفوف الأخرى (9، 10، 11) تُحذف
    def pair(m):
        if m.group(1) == "12":
            add(m.group(2))
        return " "
    t = re.sub(r"(?<!\d)(9|1[0-2])\s*(?:[./\\\-]|\(\s*)\s*(\d{1,2})(?!\d)\s*\)?", pair, t)
    # نطاق: 4-6 ← 4، 5، 6 (ما لم يكن سلسلة مثل 1-2-3)
    def rng(m):
        a, b = int(m.group(1)), int(m.group(2))
        if a < b <= a + 8:
            for n in range(a, b + 1):
                add(n)
            return " "
        return m.group(0)
    t = re.sub(r"(?<![\d\-])(\d{1,2})\s*-\s*(\d{1,2})(?![\d\-])", rng, t)
    for n in re.findall(r"\d+", t):
        if n != "12":  # «12» وحدها رقم الصف لا شعبة
            add(n)
    return "، ".join([str(n) for n in sorted(out)] + [f"مج{n}" for n in sorted(groups)])[:200]


def db_teachers(school):
    """معلمو المدرسة في قاعدة بيانات الوزارة (SQL) لاستدعائهم في النموذج."""
    seen, out = set(), []
    for t in TeacherRoster.objects.filter(school=school, source="db").order_by("name"):
        key = (t.file_number, t.family)
        if key in seen:
            continue
        seen.add(key)
        out.append(dict(name=t.name, number=t.file_number, kind=t.id_kind or "file", subject=canonical_subject(t.subject),
                        spec=t.specialization, year=t.appointment_year, sections=clean_sections(t.section_names)))
    return out


def _reconcile(school, rows):
    """يُدخل كشف المدرسة إلى كشف الفريق ويقارنه ببيانات القاعدة. يعيد ملخصًا نصيًا."""
    from schools.management.commands.import_teacher_roster import Command

    cmd = Command()
    out = io.StringIO()
    cmd.stdout = OutputWrapper(out)
    cmd.stderr = OutputWrapper(io.StringIO())
    # الصيغة الموحّدة للمادة لا تُعدّ اختلافًا عن القاعدة («الفيزياء» = «الفيزياء أحادي»)
    db_subj = {(t.file_number, t.family): t.subject for t in TeacherRoster.objects.filter(school=school, source="db")}
    for r in rows:
        orig = db_subj.get((r["file_number"], r["family"]))
        if orig and canonical_subject(orig) == canonical_subject(r["subject"]):
            r["subject"] = orig
    cmd._import_school_lists({school: [(r, r["family"]) for r in rows]})
    for r in rows:  # حقول لا يكتبها أمر الاستيراد
        TeacherRoster.objects.filter(school=school, file_number=r["file_number"], family=r["family"]).update(
            section_names=r["section_names"], id_kind=r.get("id_kind", ""), school_note=r.get("note", "")[:300]
        )
    lines = [l.strip() for l in out.getvalue().splitlines() if l.strip().startswith("الفريق")]
    return lines[0] if lines else ""


def _parse_teacher(get, i, this_year):
    """يقرأ سطر معلم ويتحقق من حقوله. يعيد (السطر الخام، السطر الصالح أو None، الأخطاء)."""
    raw = dict(id_kind=get(f"t_kind_{i}") or "file", file_number=_digits(get(f"t_file_{i}"))[:30],
               name=_clean(get(f"t_name_{i}"), 200), subject=_clean(get(f"t_subject_{i}"), 100),
               specialization=_clean(get(f"t_spec_{i}"), 100), appointment_year=_digits(get(f"t_year_{i}"))[:10],
               section_names=clean_sections(get(f"t_sections_{i}")), note=_clean(get(f"t_note_{i}"), 300))
    if not any(raw[k] for k in ("file_number", "name", "subject", "specialization", "appointment_year", "section_names")):
        return None, None, []
    n, errs = i + 1, []
    if raw["id_kind"] not in ("file", "civil"):
        raw["id_kind"] = "file"
    if not raw["file_number"].isdigit() or len(raw["file_number"]) < 5:
        errs.append(f"المعلم {n}: اكتب {'الرقم المدني' if raw['id_kind'] == 'civil' else 'الرقم الوظيفي'} أرقامًا فقط.")
    if len(raw["name"].split()) < 2:
        errs.append(f"المعلم {n}: اكتب اسم المعلم.")
    fam = family_for_subject(raw["subject"])
    if not fam:
        errs.append(f"المعلم {n}: اختر المادة التدريسية.")
    if not raw["specialization"]:
        errs.append(f"المعلم {n}: اكتب التخصص.")
    y = raw["appointment_year"]
    if not (len(y) == 4 and y.isdigit() and 1960 <= int(y) <= this_year):
        errs.append(f"المعلم {n}: عام التعيين أربعة أرقام (مثل 2015).")
    if not raw["section_names"]:
        errs.append(f"المعلم {n}: اكتب الشعب (مثل: 1، 2).")
    if errs:
        return raw, None, errs
    row = dict(raw, family=fam, sections=len(raw["section_names"].split("، ")))
    return raw, row, []


def portal_data(request):
    school = _school_from(request)
    subjects = subject_options()
    ctx = _portal_ctx(school=school, subjects=subjects, active="data", show_email=True)
    if not school:
        return render(request, "dashboard/school_portal/data.html", ctx)
    had_before = school.portal_submissions.exists()

    if request.method == "POST":
        get = request.POST.get
        by_name, by_phone = "", ""  # لا حاجة لاسم مدخل البيانات وهاتفه
        school_email = _clean(get("school_email"), 254).lower()
        note = str(get("note") or "").strip()[:2000]
        errors = []
        if not EMAIL_RE.match(school_email):
            errors.append("اكتب البريد الإلكتروني للمدرسة بشكل صحيح.")

        reps = []
        for i in range(MAX_REPS):
            r = dict(name=_clean(get(f"rep_name_{i}"), 200), job_title=_clean(get(f"rep_job_{i}"), 150),
                     phone=_digits(get(f"rep_phone_{i}"))[:30], email=_clean(get(f"rep_email_{i}"), 254).lower())
            if not any(r.values()):
                continue
            n = len(reps) + 1
            if len(r["name"].split()) < 3:
                errors.append(f"الممثل {n}: اكتب الاسم ثلاثيًا على الأقل.")
            if not r["job_title"]:
                errors.append(f"الممثل {n}: اكتب الوظيفة.")
            if not PHONE_RE.match(r["phone"]):
                errors.append(f"الممثل {n}: رقم الهاتف ثمانية أرقام.")
            if not EMAIL_RE.match(r["email"]):
                errors.append(f"الممثل {n}: اكتب البريد الإلكتروني بشكل صحيح.")
            reps.append(r)
        if not reps:
            errors.append("أضف ممثلًا واحدًا على الأقل.")

        this_year = timezone.localdate().year
        rows, raws, seen = [], [], set()
        for i in range(MAX_TEACHERS):
            raw, row, errs = _parse_teacher(get, i, this_year)
            if raw is None:
                continue
            if school.team in CIVIL_TEAMS:  # المدارس الخاصة: الرقم المدني دائمًا
                raw["id_kind"] = "civil"
                if row:
                    row["id_kind"] = "civil"
            raws.append(raw)
            errors.extend(errs)
            if row and (row["file_number"], row["family"]) not in seen:
                seen.add((row["file_number"], row["family"]))
                rows.append(row)
        if not raws:
            errors.append("أضف معلمًا واحدًا على الأقل.")

        if errors:
            ctx.update(errors=errors[:12], more_errors=max(len(errors) - 12, 0), by_name=by_name, by_phone=by_phone,
                       school_email=school_email, note=note, reps=reps or [{}], teachers=raws or [{}],
                       db_list=db_teachers(school))
            return render(request, "dashboard/school_portal/data.html", ctx)

        with transaction.atomic():
            School.objects.filter(pk=school.pk).update(email=school_email)
            SchoolRepresentative.objects.filter(school=school).delete()
            for n, r in enumerate(reps, 1):
                SchoolRepresentative.objects.create(school=school, order=n, **r)
            summary = _reconcile(school, rows)
            SchoolDataSubmission.objects.create(school=school, by_name=by_name, by_phone=by_phone, note=note,
                                                teachers=len(rows), reps=len(reps), summary=summary[:300])
        try:
            from dashboard.audit import log_action
            log_action("update", target_type="بوابة المدارس", target_id=school.pk, team=school.team,
                       username=f"{school.name} (بوابة المدارس)"[:150],
                       description=f"بيانات {school.name}: {len(rows)} معلمًا، {len(reps)} ممثلًا.")
        except Exception:  # noqa: BLE001
            pass
        word = "تم التعديل بنجاح" if had_before else "تم الحفظ بنجاح"
        messages.success(request, f"✔ {word}: بيانات {school.name} ({len(rows)} معلمًا و{len(reps)} ممثلًا) وصلت إلى فريق الفحص.")
        return redirect(reverse("school_portal_data") + f"?school={school.pk}&saved=1")

    last = school.portal_submissions.first()
    # الاستدعاء التلقائي: ما حفظته المدرسة، وإلا كشفها الموجود في النظام، وإلا معلموها في قاعدة الوزارة (SQL)
    listed = _active_rows(school).filter(in_school_list=True)
    if had_before:
        qs, loaded_from = listed, "saved"
    elif listed.exists():
        qs, loaded_from = listed, "system"
    else:
        qs, loaded_from = _active_rows(school), "db"
    teachers, seen = [], set()
    for t in qs:
        subj = canonical_subject(t.subject)
        if (t.file_number, subj) in seen:
            continue
        seen.add((t.file_number, subj))
        teachers.append(dict(id_kind="civil" if school.team in CIVIL_TEAMS else (t.id_kind or "file"), file_number=t.file_number, name=t.name, subject=subj,
                             specialization=t.specialization, appointment_year=t.appointment_year,
                             section_names=clean_sections(t.section_names), note=t.school_note))
    reps = [dict(name=r.name, job_title=r.job_title, phone=r.phone, email=r.email) for r in school.representatives.all()]
    ctx.update(teachers=teachers or [{}], reps=reps or [{}], last=last, had_before=had_before,
               loaded=bool(teachers), loaded_from=loaded_from, db_list=db_teachers(school),
               civil_only=school.team in CIVIL_TEAMS,
               school_email=school.email, note=last.note if last else "",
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


def team_caps(team, n_days):
    """سقف اليوم لكل فريق محسوب من حجمه:
    - المدارس في اليوم = عدد مدارس الفريق ÷ عدد أيام الفحص (مقرّبًا للأعلى).
    - المعلمون في اليوم = مجموع معلمي الفريق ÷ عدد الأيام مع هامش 10% للتوازن،
      ولا يقل عن عدد معلمي أكبر مدرسة حتى تجد كل مدرسة يومًا يتسع لها."""
    import math
    n_schools = School.objects.filter(team=team).count()
    counts = list(TeacherRoster.objects.filter(school__team=team, reserve=False, excluded=False)
                  .values("school").annotate(c=Count("id")).values_list("c", flat=True))
    total = sum(counts)
    biggest = max(counts, default=0)
    d = max(n_days, 1)
    avg = math.ceil(total / d) if total else 0
    return dict(schools=n_schools, teachers=total, days=n_days, avg_teachers=avg, biggest=biggest,
                max_schools=max(1, math.ceil(n_schools / d)),
                max_teachers=max(math.ceil(total / d * 1.1), biggest, 1))


def booking_state(win, today=None):
    today = today or timezone.localdate()
    if not win.is_open:
        return "closed", "الحجز غير متاح حاليًا."
    if not (win.start_date and win.end_date) or not win.weekdays:
        return "closed", "لم تُحدَّد فترة الفحص بعد."
    if win.end_date <= today:
        return "closed", "انتهت فترة الحجز."
    return "open", ""


# ---------------- تنبيه المدرسة عند حجز أو تغيير الموعد ----------------
def _fmt_day(d):
    return f"{WEEKDAY_NAMES[d.weekday()]} {d:%d/%m/%Y}" if d else "—"


def change_message(ch):
    school = ch.school
    lines = [
        f"تنبيه من نظام الفحص والتدقيق – بوابة المدارس",
        f"",
        f"المدرسة: {school.name}" + (f" (رمز {school.code})" if school.code else ""),
        f"الفريق المشرف: {school.get_team_display()}",
    ]
    if ch.old_date:
        lines += [f"تم تغيير موعد الفحص من: {_fmt_day(ch.old_date)}", f"إلى: {_fmt_day(ch.new_date)}"]
    else:
        lines += [f"تم حجز موعد الفحص يوم: {_fmt_day(ch.new_date)}"]
    lines += [
        f"بواسطة: {ch.by_name} – هاتف {ch.by_phone}",
        f"وقت العملية: {timezone.localtime(ch.at):%d/%m/%Y %H:%M}",
        "",
        "إذا لم تقم المدرسة بهذا الإجراء فيُرجى التواصل فورًا مع فريق الفحص والتدقيق.",
    ]
    return "\n".join(lines)


def _recipients(school):
    out = []
    for e in [school.email] + [r.email for r in school.representatives.all()]:
        e = (e or "").strip()
        if e and e.lower() not in [x.lower() for x in out]:
            out.append(e)
    return out


def _send_change_email(ch_id):
    """يُرسل في خيط منفصل حتى لا تنتظر صفحة الحجز خادم البريد."""
    from django.db import close_old_connections
    close_old_connections()
    try:
        ch = BookingChange.objects.select_related("school").get(pk=ch_id)
        to = _recipients(ch.school)
        from dashboard.school_send import email_configured
        if not to or not email_configured():
            ch.email_status = "off" if to else "noaddr"
            ch.emailed_to = ", ".join(to)
            ch.save(update_fields=["email_status", "emailed_to"])
            return
        from django.core.mail import EmailMessage
        subject = ("تغيير موعد الفحص" if ch.old_date else "حجز موعد الفحص") + f" – {ch.school.name}"
        EmailMessage(subject, change_message(ch), None, to).send()
        ch.email_status, ch.emailed_to = "sent", ", ".join(to)
        ch.save(update_fields=["email_status", "emailed_to"])
    except Exception:  # noqa: BLE001
        try:
            BookingChange.objects.filter(pk=ch_id).update(email_status="failed")
        except Exception:  # noqa: BLE001
            pass
    finally:
        close_old_connections()


def staff_name(user):
    """اسم الموظف ودوره لتسجيله في تغيير الموعد."""
    roles = {"leader": "رئيس الفريق", "secretary": "المقرر", "supervisor": "المشرف العام"}
    try:
        from members.models import MemberAccess
        acc = MemberAccess.objects.select_related("member").filter(user=user).first()
        if acc and acc.member:
            return f"{acc.member.name} – {roles.get(acc.member.role, 'فريق الفحص')}"[:200]
    except Exception:  # noqa: BLE001
        pass
    name = user.get_full_name() or user.get_username()
    return f"{name} – {'مدير النظام' if user.is_superuser else 'فريق الفحص'}"[:200]


def notify_change(request, school, old_date, new_date, by_name, by_phone):
    """يسجّل الحجز/التغيير ويرسل تنبيه البريد. يُستدعى من بوابة المدارس ومن خطة الزيارات."""
    ip = (request.META.get("HTTP_CF_CONNECTING_IP") or request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0]
          or request.META.get("REMOTE_ADDR", ""))[:64]
    ch = BookingChange.objects.create(school=school, old_date=old_date, new_date=new_date,
                                      by_name=by_name, by_phone=by_phone, ip=ip)
    import threading
    threading.Thread(target=_send_change_email, args=(ch.pk,), daemon=True).start()
    return _recipients(school)


def wa_links(ch):
    """روابط واتساب جاهزة لكل ممثل (تُفتح بضغطة من صفحة الإعدادات)."""
    from urllib.parse import quote
    from dashboard.school_send import wa_number
    text = quote(change_message(ch))
    out = []
    for r in ch.school.representatives.all():
        n = wa_number(r.phone)
        if n:
            out.append(dict(name=r.name, phone=r.phone, url=f"https://wa.me/{n}?text={text}"))
    return out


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
    has_data = my_n > 0 and school.portal_submissions.exists() and school.representatives.exists()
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
        elif not has_data:
            error = "أكمل بيانات الممثلين ومعلمي الصف الثاني عشر واحفظها أولًا من صفحة «بيانات المعلمين والممثلين»، ثم احجز."
        elif day not in days or day <= today:
            error = "اختر يومًا متاحًا من الأيام المعروضة."
        if not error:
            with transaction.atomic():
                caps = team_caps(school.team, len(days))
                load = day_load(school.team, [day])[day]
                others = [(s, n) for s, n in load["schools"] if s.pk != school.pk]
                used_t = sum(n for _, n in others)
                if len(others) >= caps["max_schools"]:
                    error = "اكتمل عدد المدارس في هذا اليوم. اختر يومًا آخر."
                elif used_t + my_n > caps["max_teachers"]:
                    error = (f"لا يتسع هذا اليوم لعدد معلمي مدرستكم ({my_n}): "
                             f"المتبقي {max(caps['max_teachers'] - used_t, 0)} معلمًا فقط. اختر يومًا آخر.")
                else:
                    old_date = visit.visit_date if visit else None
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
            if old_date != day:
                to = notify_change(request, school, old_date, day, by_name, by_phone)
                if to:
                    messages.info(request, "📧 أُرسل تنبيه بالموعد إلى بريد المدرسة وبريد ممثليها: " + "، ".join(to))
        return redirect(reverse("school_portal_booking") + f"?school={school.pk}")

    caps = team_caps(school.team, len(days))
    load = day_load(school.team, days)
    cells = []
    for d in days:
        l = load[d]
        others = [s for s, _ in l["schools"] if s.pk != school.pk]
        used_t = sum(n for s, n in l["schools"] if s.pk != school.pk)
        left_s = caps["max_schools"] - len(others)
        left_t = caps["max_teachers"] - used_t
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
        if status == "free" and not has_data:
            status = "nodata"
        cells.append(dict(day=d, name=WEEKDAY_NAMES[d.weekday()], status=status,
                          left_s=max(left_s, 0), left_t=max(left_t, 0),
                          total_t=sum(n for _, n in l["schools"]), total_s=len(l["schools"]),
                          booked=[(sc.name, n) for sc, n in l["schools"] if sc.pk != school.pk]))
    weeks = []
    for c in cells:
        key = c["day"] - datetime.timedelta(days=(c["day"].weekday() + 1) % 7)  # بداية الأسبوع (الأحد)
        if not weeks or weeks[-1]["start"] != key:
            weeks.append({"start": key, "cells": []})
        weeks[-1]["cells"].append(c)
    ctx.update(weeks=weeks, current=current, my_n=my_n, has_data=has_data, caps=caps,
               booked_at=visit.booked_at if (visit and current) else None, booked_by=visit.booked_by if visit else "",
               current_name=WEEKDAY_NAMES[current.weekday()] if current else "",
               old_visit=visit.visit_date if (visit and not current) else None,
               by_name=visit.booked_by if visit else "", by_phone=visit.booked_phone if visit else "")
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
        win.note = _clean(request.POST.get("note"), 300)
        win.is_open = request.POST.get("is_open") == "1"
        if win.start_date and win.end_date and win.end_date < win.start_date:
            messages.error(request, "تاريخ النهاية قبل تاريخ البداية.")
        else:
            win.save()
            try:
                from dashboard.audit import log_action
                log_action("update", target_type="فترة حجز المواعيد",
                           description=f"{win.start_date} → {win.end_date} · {len(_days(win))} يومًا · {'مفتوح' if win.is_open else 'مغلق'}")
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
            id=t, name=tname, total=len(schools), booked=len(booked), plan_url=reverse("visit_plan", args=[t]),
            caps=team_caps(t, len(days)),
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
    changes = []
    for ch in BookingChange.objects.select_related("school").prefetch_related("school__representatives")[:40]:
        changes.append(dict(ch=ch, wa=wa_links(ch), old=_fmt_day(ch.old_date) if ch.old_date else "", new=_fmt_day(ch.new_date)))
    host = request.get_host()
    local = host.split(":")[0] in ("127.0.0.1", "localhost")
    base = ("http://" if local else "https://") + host  # النفق الآمن يمرّر الطلب بـ http داخليًا
    return render(request, "dashboard/school_portal/admin.html", {
        "win": win, "weekday_choices": [(d, WEEKDAY_NAMES[d]) for d in [6, 0, 1, 2, 3, 4, 5]],
        "days_count": len(days), "teams": teams, "subs": last_subs, "changes": changes,
        "total_schools": School.objects.count(),
        "links": {
            "home": base + reverse("school_portal"),
            "data": base + reverse("school_portal_data"),
            "booking": base + reverse("school_portal_booking"),
        },
    })


# ---------------------------------------------------------------- تصدير واستيراد (مدير النظام)
TEACHER_COLS = ["الفريق", "رمز المدرسة", "المدرسة", "نوع الرقم", "الرقم", "اسم المعلم", "المادة",
                "التخصص", "عام التعيين", "الشعب", "ملاحظات"]
REP_COLS = ["الفريق", "رمز المدرسة", "المدرسة", "بريد المدرسة", "الترتيب", "الاسم", "الوظيفة", "الهاتف", "البريد الإلكتروني"]
KIND_LABEL = {"file": "الوظيفي", "civil": "المدني"}


def _require_admin(request):
    from django.core.exceptions import PermissionDenied

    if not request.user.is_authenticated or not request.user.is_superuser:
        raise PermissionDenied("هذه الصفحة متاحة لمدير النظام فقط")


def portal_export(request):
    import csv
    from django.http import HttpResponse

    _require_admin(request)
    kind = request.GET.get("kind", "teachers")
    buf = io.StringIO()
    w = csv.writer(buf)
    if kind == "reps":
        w.writerow(REP_COLS)
        for r in SchoolRepresentative.objects.select_related("school").order_by("school__team", "school__name", "order"):
            s = r.school
            w.writerow([s.team, s.code, s.name, s.email, r.order, r.name, r.job_title, r.phone, r.email])
        name = "school_representatives"
    else:
        w.writerow(TEACHER_COLS)
        rows = (TeacherRoster.objects.filter(in_school_list=True, reserve=False).select_related("school")
                .order_by("school__team", "school__name", "subject", "name"))
        for t in rows:
            s = t.school
            w.writerow([s.team, s.code, s.name, KIND_LABEL["civil" if s.team in CIVIL_TEAMS else (t.id_kind or "file")], t.file_number, t.name,
                        canonical_subject(t.subject), t.specialization, t.appointment_year, clean_sections(t.section_names), t.school_note])
        name = "school_teachers_grade12"
    resp = HttpResponse("\ufeff" + buf.getvalue(), content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="{name}_{timezone.localdate():%Y%m%d}.csv"'
    return resp


def _read_table(upload):
    """صفوف ملف CSV أو Excel كقواميس بأسماء الأعمدة."""
    import os
    import tempfile

    from dashboard.marks_register import iter_csv, iter_xlsx

    ext = os.path.splitext(upload.name or "")[1].lower()
    fd, path = tempfile.mkstemp(suffix=ext or ".csv")
    try:
        with os.fdopen(fd, "wb") as f:
            for chunk in upload.chunks():
                f.write(chunk)
        it = iter_xlsx(path) if ext in (".xlsx", ".xlsm") else iter_csv(path)
        head, out = None, []
        for r in it:
            r = [str(x or "").strip() for x in r]
            if head is None:
                if any(r):
                    head = r
                continue
            if any(r):
                out.append({head[i]: (r[i] if i < len(r) else "") for i in range(len(head))})
        return head or [], out
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def portal_import(request):
    from collections import defaultdict

    _require_admin(request)
    up = request.FILES.get("file")
    if request.method != "POST" or not up:
        messages.error(request, "اختر ملفًا للاستيراد.")
        return redirect("school_portal_admin")
    if not (up.name or "").lower().endswith((".csv", ".txt", ".xlsx", ".xlsm")):
        messages.error(request, "الملف يجب أن يكون CSV أو Excel (xlsx).")
        return redirect("school_portal_admin")
    try:
        head, rows = _read_table(up)
    except Exception as exc:  # noqa: BLE001
        messages.error(request, f"تعذرت قراءة الملف: {exc}")
        return redirect("school_portal_admin")
    schools = {s.code: s for s in School.objects.all()}
    groups, missing, bad = defaultdict(list), set(), 0

    if "اسم المعلم" in head:
        this_year = timezone.localdate().year
        for r in rows:
            s = schools.get(_digits(r.get("رمز المدرسة")))
            if not s:
                missing.add(r.get("رمز المدرسة") or r.get("المدرسة", ""))
                continue
            kind = "civil" if ("مدني" in (r.get("نوع الرقم") or "") or s.team in CIVIL_TEAMS) else "file"
            vals = {"t_kind_0": kind, "t_file_0": r.get("الرقم"), "t_name_0": r.get("اسم المعلم"),
                    "t_subject_0": r.get("المادة"), "t_spec_0": r.get("التخصص"), "t_year_0": r.get("عام التعيين"),
                    "t_sections_0": r.get("الشعب"), "t_note_0": r.get("ملاحظات")}
            raw, row, errs = _parse_teacher(vals.get, 0, this_year)
            if row:
                groups[s].append(row)
            elif raw:
                bad += 1
        with transaction.atomic():
            for s, items in groups.items():
                uniq = {(x["file_number"], x["family"]): x for x in items}
                _reconcile(s, list(uniq.values()))
                SchoolDataSubmission.objects.create(school=s, by_name=f"استيراد: {request.user.get_username()}"[:200],
                                                    teachers=len(uniq), reps=s.representatives.count(),
                                                    summary="استيراد من مدير النظام")
        what = f"المعلمين لـ {len(groups)} مدرسة ({sum(len(v) for v in groups.values())} سطرًا)"
    elif "الوظيفة" in head and "الاسم" in head:
        for r in rows:
            s = schools.get(_digits(r.get("رمز المدرسة")))
            if not s:
                missing.add(r.get("رمز المدرسة") or r.get("المدرسة", ""))
                continue
            name = _clean(r.get("الاسم"), 200)
            if not name:
                bad += 1
                continue
            groups[s].append(dict(name=name, job_title=_clean(r.get("الوظيفة"), 150),
                                  phone=_digits(r.get("الهاتف"))[:30],
                                  email=_clean(r.get("البريد الإلكتروني"), 254).lower(),
                                  school_email=_clean(r.get("بريد المدرسة"), 254).lower()))
        with transaction.atomic():
            for s, items in groups.items():
                SchoolRepresentative.objects.filter(school=s).delete()
                for n, x in enumerate(items, 1):
                    se = x.pop("school_email")
                    if se and EMAIL_RE.match(se):
                        School.objects.filter(pk=s.pk).update(email=se)
                    SchoolRepresentative.objects.create(school=s, order=n, **x)
        what = f"الممثلين لـ {len(groups)} مدرسة"
    else:
        messages.error(request, "لم أتعرف على الملف. استخدم ملفًا مُصدَّرًا من هذه الصفحة (أعمدة المعلمين أو الممثلين).")
        return redirect("school_portal_admin")

    try:
        from dashboard.audit import log_action
        log_action("update", target_type="بوابة المدارس", description=f"استيراد {what} من ملف {up.name}"[:1000])
    except Exception:  # noqa: BLE001
        pass
    msg = f"تم استيراد {what}."
    if bad:
        msg += f" أسطر ناقصة لم تُستورد: {bad}."
    if missing:
        msg += f" رموز مدارس غير موجودة: {len(missing)}."
    messages.success(request, msg)
    return redirect("school_portal_admin")


# ---------------------------------------------------------------- 3) شهادات الشكر والتقدير ولوحة التميّز
def _cert_preview(request):
    """معاينة لمستخدمي النظام فقط: تُعرض النتائج قبل النشر (?preview=1)."""
    return request.GET.get("preview") == "1" and request.user.is_authenticated


def _cert_period(request, preview=False):
    from dashboard.certificates import audit_periods, published_periods

    periods = audit_periods() if preview else published_periods()
    want = (request.GET.get("year", ""), request.GET.get("semester", ""))
    return periods, (want if want in periods else (periods[0] if periods else None))


def portal_certificates(request):
    """لوحة المدارس المتميزة وطباعة شهادة المدرسة. لا تظهر إلا الشهادات التي نشرها الفريق."""
    from dashboard.certificates import SEMESTER_NAMES, published_data

    school = _school_from(request)
    preview = _cert_preview(request)
    periods, period = _cert_period(request, preview)
    ctx = _portal_ctx(school=school, active="certs", preview=preview, periods=[
        {"year": y, "semester": s, "label": f"{y}م – الفصل {SEMESTER_NAMES[s]}"} for y, s in periods])
    if period:
        teams = published_data(*period, preview=preview)
        eligible = [s for t in teams for s in t["eligible"]]
        mine = None
        if school:
            team = next((t for t in teams if t["team"]["id"] == school.team), None)
            if team is None:
                mine = "unpublished"
            elif any(s["school"].pk == school.pk for s in team["eligible"]):
                mine = "eligible"
            else:
                mine = "not" if school.pk in team["audited_ids"] else "unaudited"
        ctx.update(period={"year": period[0], "semester": period[1], "sem_name": SEMESTER_NAMES[period[1]]},
                   teams=teams, n_eligible=len(eligible), n_audited=sum(t["audited"] for t in teams), mine=mine)
    return render(request, "dashboard/school_portal/certificates.html", ctx)


def portal_certificate_print(request):
    """شهادة المدرسة للطباعة أو الحفظ PDF، إن كانت منشورة ومستحقة."""
    from django.http import Http404

    from dashboard.certificates import SEMESTER_NAMES, _year_display, published_data

    school = _school_from(request)
    preview = _cert_preview(request)
    _periods, period = _cert_period(request, preview)
    if not school or not period:
        raise Http404("الشهادة غير متاحة")
    items = [s for t in published_data(*period, preview=preview) for s in t["eligible"] if s["school"].pk == school.pk]
    if not items:
        raise Http404("الشهادة غير متاحة لهذه المدرسة")
    return render(request, "dashboard/certificates_print.html", {
        "items": items, "semester_name": SEMESTER_NAMES[period[1]], "year_display": _year_display(period[0]),
        "academic_year": period[0], "today": timezone.localdate(),
    })
