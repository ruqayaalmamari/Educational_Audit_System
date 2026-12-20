"""
استيراد قائمة المعلمين الخاضعين للفحص من ملف JSON.

    python manage.py import_teacher_roster teacher_roster_gov_2026.json            (معاينة فقط)
    python manage.py import_teacher_roster teacher_roster_gov_2026.json --apply    (تنفيذ)

- تُربط كل سطر بالمدرسة عن طريق رمزها، ويُتجاهل أي رمز غير موجود في النظام.
- عند التنفيذ تُستبدل قائمة كل مدرسة واردة في الملف (من المصدر نفسه)،
  مع الإبقاء على حالة «غير خاضع للفحص» وسببها للمعلم نفسه إن وُجد سابقًا.
- يُقبل ملف Excel أيضًا إذا كانت مكتبة openpyxl مثبتة (الأعمدة: المدرسة، الرمز، الولاية، المادة، الرقم الوظيفي، المعلم، عدد الشعب).
"""

import json
from collections import Counter, defaultdict
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from schools.models import School, TeacherRoster
from schools.roster import family_for_subject


def _read(path):
    p = Path(path)
    if not p.exists():
        raise CommandError(f"الملف غير موجود: {path}")
    if p.suffix.lower() == ".json":
        data = json.loads(p.read_text(encoding="utf-8"))
        return data["rows"] if isinstance(data, dict) else data
    try:
        import openpyxl
    except ImportError:
        raise CommandError("لقراءة Excel ثبّت openpyxl أو حوّل الملف إلى JSON.")
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    rows = []
    for r in wb.worksheets[0].iter_rows(values_only=True):
        if not r or not r[0] or not r[4] or str(r[0]).strip() == "المدرسة":
            continue
        rows.append({
            "school": str(r[0]).strip(), "code": str(r[1] or "").strip(), "wilayat": str(r[2] or "").strip(),
            "subject": str(r[3] or "").strip(), "file_number": str(r[4]).strip(), "name": str(r[5] or "").strip(),
            "sections": int(r[6] or 0) if str(r[6] or "0").isdigit() else 0,
        })
    return rows


FIELDS = ("name", "subject", "family", "sections", "appointment_year", "specialization")


def _norm(v):
    return " ".join(str(v or "").replace("ى", "ي").replace("ة", "ه").replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").split())


def _apply_school(b, school):
    """يطبّق بيانات كشف المدرسة على المعلم ويحفظ قيم القاعدة المختلفة في db_values. يعيد True إن وُجد اختلاف."""
    try:
        dbv = json.loads(b.db_values or "{}")
    except ValueError:
        dbv = {}
    orig = {k: dbv.get(k, getattr(b, k)) for k in FIELDS}  # قيم القاعدة الأصلية
    diff = {}
    for k in FIELDS:
        new = school.get(k)
        if new in (None, "", 0):
            new = orig[k]
        if k == "family":
            if new != orig[k]:
                diff[k] = orig[k]
        elif _norm(new) != _norm(orig[k]) and orig[k] not in (None, "", 0):
            diff[k] = orig[k]
        setattr(b, k, new)
    b.db_values = json.dumps(diff, ensure_ascii=False) if (diff and b.source == "db") else ""
    b.diff_kind, b.school_values = "", ""
    if b.source == "db":
        b.pending_review = False
    return bool(diff)


class Command(BaseCommand):
    help = "استيراد قائمة المعلمين الخاضعين للفحص لكل مدرسة"

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--apply", action="store_true", help="تنفيذ الاستيراد (بدونه معاينة فقط)")
        parser.add_argument("--source", default="db", choices=["db", "school", "manual"])

    def handle(self, path, apply=False, source="db", **opts):
        rows = _read(path)
        schools = {s.code: s for s in School.objects.all()}
        by_school = defaultdict(list)
        missing = Counter()
        no_form = Counter()
        for r in rows:
            code = str(r.get("code", "")).strip()
            if code.endswith(".0"):
                code = code[:-2]
            school = schools.get(code)
            if not school:
                missing[f"{r.get('school', '')} ({code or 'بلا رمز'})"] += 1
                continue
            fam = family_for_subject(r.get("subject", ""))
            if not fam:
                no_form[r.get("subject", "")] += 1
                continue  # مادة بلا استمارة فحص: لا تُستورد
            by_school[school].append((r, fam))

        total = sum(len(v) for v in by_school.values())
        self.stdout.write(f"الأسطر: {len(rows)} · مطابقة لمدارس النظام: {total} في {len(by_school)} مدرسة")
        teams = Counter()
        for s, v in by_school.items():
            teams[s.team] += len(v)
        for t in sorted(teams):
            self.stdout.write(f"  الفريق {t}: {teams[t]} معلم/مادة")
        if missing:
            self.stdout.write(self.style.WARNING("مدارس غير موجودة في النظام (تُتجاهل):"))
            for k, n in missing.most_common():
                self.stdout.write(f"  - {k}: {n}")
        if no_form:
            self.stdout.write(self.style.WARNING("مواد لا توجد لها استمارة (لم تُستورد):"))
            for k, n in no_form.most_common():
                self.stdout.write(f"  - {k}: {n}")

        if not apply:
            self.stdout.write(self.style.NOTICE("معاينة فقط. أعد التشغيل مع --apply للتنفيذ."))
            return

        if source == "school":
            self._import_school_lists(by_school)
            return

        created = 0
        with transaction.atomic():
            for school, items in by_school.items():
                old = {
                    (o.file_number, o.subject): o
                    for o in TeacherRoster.objects.filter(school=school, source=source)
                }
                TeacherRoster.objects.filter(school=school, source=source).delete()
                seen = set()
                for r, fam in items:
                    fn = str(r.get("file_number", "")).strip()
                    if fn.endswith(".0"):
                        fn = fn[:-2]
                    subj = str(r.get("subject", "")).strip()
                    if not fn or (fn, subj) in seen:
                        continue
                    if TeacherRoster.objects.filter(school=school, file_number=fn, subject=subj).exists():
                        continue  # موجود من مصدر آخر
                    seen.add((fn, subj))
                    prev = old.get((fn, subj))
                    TeacherRoster.objects.create(
                        school=school, team=school.team, file_number=fn,
                        name=str(r.get("name", "")).strip()[:200], subject=subj[:100], family=fam,
                        sections=int(r.get("sections") or 0), source=source,
                        appointment_year=str(r.get("appointment_year") or "").strip()[:10],
                        specialization=str(r.get("specialization") or "").strip()[:100],
                        excluded=prev.excluded if prev else False,
                        exclude_reason=prev.exclude_reason if prev else "",
                        reserve=prev.reserve if prev else False,
                        from_db_form=prev.from_db_form if prev else False,
                    )
                    created += 1
        self.stdout.write(self.style.SUCCESS(f"تم الاستيراد: {created} سطرًا في {len(by_school)} مدرسة."))

    # ---------- كشوف المدارس: مقارنة بقاعدة البيانات ----------
    def _import_school_lists(self, by_school):
        from schools.roster import name_similarity, notify_reviewers

        team_stats = defaultdict(lambda: Counter())
        with transaction.atomic():
            for school, items in by_school.items():
                stats = team_stats[school.team]
                stats["schools"] += 1
                # إعادة الحساب من جديد عند رفع الكشف مرة أخرى
                TeacherRoster.objects.filter(school=school, source="school").delete()
                TeacherRoster.objects.filter(school=school).exclude(diff_kind="").update(
                    diff_kind="", school_values="", pending_review=False
                )
                # يُعاد حساب «القاعدة فقط» من جديد
                TeacherRoster.objects.filter(school=school, reserve=True).update(reserve=False)
                TeacherRoster.objects.filter(school=school).update(in_school_list=False)
                base = list(TeacherRoster.objects.filter(school=school))
                plain = not base  # لا يوجد كشف قاعدة بيانات (مثل المدارس الخاصة)
                index = {(b.file_number, b.family): b for b in base}
                matched = set()
                seen = set()
                unmatched = []
                for r, fam in items:
                    fn = str(r.get("file_number", "")).strip()
                    if fn.endswith(".0"):
                        fn = fn[:-2]
                    subj = str(r.get("subject", "")).strip()[:100]
                    name = str(r.get("name", "")).strip()[:200]
                    sections = int(r.get("sections") or 0)
                    if not fn or (fn, fam) in seen:
                        continue
                    seen.add((fn, fam))
                    year = str(r.get("appointment_year") or "").strip()[:10]
                    spec = str(r.get("specialization") or "").strip()[:100]
                    b = index.get((fn, fam))
                    if b is not None:
                        matched.add(b.pk)
                        b.from_db_form = False  # موجود في كشف المدرسة
                        b.in_school_list = True
                        if b.excluded:
                            b.save()
                            continue
                        if b.source == "form":
                            # المضاف من استمارة موجود فعلًا في كشف المدرسة: يصبح من الكشف
                            b.source = "school"
                            b.pending_review = False
                            stats["confirmed"] += 1
                        # كشف المدرسة هو المعتمد: تُطبّق بياناته وتُحفظ بيانات القاعدة المختلفة للاطلاع
                        if _apply_school(b, dict(name=name, subject=subj, family=fam, sections=sections,
                                                 appointment_year=year, specialization=spec)):
                            stats["changed"] += 1
                        b.save()
                        continue
                    unmatched.append(dict(fn=fn, fam=fam, subj=subj, name=name, sections=sections, year=year, spec=spec))

                # المعلم نفسه بمادة مختلفة: يُعرض فرقًا واحدًا في المادة بدل «ناقص» و«جديد»
                if not plain:
                    free = defaultdict(list)
                    for b in base:
                        if b.pk not in matched and not b.excluded and b.source != "form":
                            free[b.file_number].append(b)
                    rest = []
                    for u in unmatched:
                        cands = free.get(u["fn"])
                        if cands:
                            b = cands.pop(0)
                            matched.add(b.pk)
                            b.from_db_form = False
                            b.in_school_list = True
                            _apply_school(b, dict(name=u["name"], subject=u["subj"], family=u["fam"], sections=u["sections"],
                                                  appointment_year=u["year"], specialization=u["spec"]))
                            b.save()
                            stats["changed"] += 1
                        else:
                            rest.append(u)
                    unmatched = rest

                # البطاقة تعرض كشف المدرسة: من ورد فيه فقط يُعتمد مباشرة
                for u in unmatched:
                    TeacherRoster.objects.create(
                        school=school, team=school.team, file_number=u["fn"], name=u["name"], subject=u["subj"],
                        family=u["fam"], sections=u["sections"], source="school",
                        appointment_year=u["year"], specialization=u["spec"], in_school_list=True,
                    )
                    stats["created" if plain else "new"] += 1
                if not plain:
                    for b in base:
                        if b.pk in matched or b.excluded:
                            continue
                        if b.source in ("form", "manual") or b.from_db_form:
                            continue  # أضافه فاحص أو المقرر: يبقى في الكشف
                        # في القاعدة فقط: لا يظهر في البطاقة، ويبقى متاحًا في قائمة الاستمارات
                        b.reserve = True
                        b.pending_review = False
                        b.save(update_fields=["reserve", "pending_review", "updated_at"])
                        stats["missing"] += 1

        for team, st in sorted(team_stats.items()):
            self.stdout.write(
                f"الفريق {team}: {st['schools']} مدرسة · كشف جديد: {st['created']} · "
                f"في كشف المدرسة فقط (أُضيفوا للبطاقة): {st['new']} · في القاعدة فقط (متاحون في الاستمارات): {st['missing']} · "
                f"بيانات مختلفة عن القاعدة (اعتُمد كشف المدرسة): {st['changed']} · تأكيد مضافين من الاستمارات: {st['confirmed']}"
            )
            diffs = st["changed"]
            if diffs or st["created"]:
                body = (
                    f"وصلت كشوف {st['schools']} مدرسة من مدارس الفريق.\n"
                    + (f"• مدارس أُضيف كشفها لأول مرة: {st['created']} معلم\n" if st["created"] else "")
                    + (f"• في كشف المدرسة فقط (جدد أو بدلاء): {st['new']}\n" if st["new"] else "")
                    + (f"• في القاعدة فقط (نقل أو إجازة؟): {st['missing']}\n" if st["missing"] else "")
                    + (f"• بيانات مختلفة بين الكشفين: {st['changed']}\n" if st["changed"] else "")
                    + "\nراجعها من بطاقة «مراجعة كشوف المعلمين» في صفحة الفريق."
                )
                try:
                    notify_reviewers(team, "📋 وصلت كشوف المدارس – فروق تحتاج مراجعة", body, once_unread=False)
                except Exception:
                    pass
        self.stdout.write(self.style.SUCCESS("تمت مقارنة كشوف المدارس."))
