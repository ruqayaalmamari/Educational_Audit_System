"""
تصحيح المعلمين المصنّفين «غير موجودين بالكشفين» وهم في الحقيقة في كشف المدرسة أو كشف القاعدة
(اختارهم الفاحص من القائمة بمادة أخرى، أو وصل كشف المدرسة بعد حفظ الاستمارة).

    python manage.py reconcile_form_teachers                 (معاينة)
    python manage.py reconcile_form_teachers --apply
    (يقرأ teacher_roster_schools_2026.json و teacher_roster_gov_2026.json من مجلد المشروع إن وُجدا)
"""

from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from schools.models import School, TeacherRoster
from schools.roster import family_for_subject


def nf(v):
    v = str(v or "").strip()
    if v.endswith(".0"):
        v = v[:-2]
    return v.lstrip("0")


def _load(path):
    from .import_teacher_roster import _read

    if not path or not Path(path).is_file():
        return {}
    codes = {s.code: s.id for s in School.objects.all()}
    out = {}
    for r in _read(path):
        code = str(r.get("code", "")).strip()
        if code.endswith(".0"):
            code = code[:-2]
        sid = codes.get(code)
        if sid:
            out.setdefault((sid, nf(r.get("file_number"))), []).append(r)
    return out


class Command(BaseCommand):
    help = "تصحيح تصنيف المعلمين المضافين من الاستمارات"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--schools", default=str(Path(settings.BASE_DIR) / "data" / "teacher_roster_schools_2026.json"))
        parser.add_argument("--db", default=str(Path(settings.BASE_DIR) / "data" / "teacher_roster_gov_2026.json"))

    def handle(self, apply=False, schools=None, db=None, **opts):
        school_list = _load(schools)
        db_list = _load(db)
        stats = {"dup": 0, "reserve": 0, "school": 0, "db": 0, "kept": 0}
        with transaction.atomic():
            for r in TeacherRoster.objects.filter(source="form", excluded=False).select_related("school"):
                key = (r.school_id, nf(r.file_number))
                sibs = [s for s in TeacherRoster.objects.filter(school_id=r.school_id).exclude(pk=r.pk)
                        if nf(s.file_number) == key[1]]
                live = [s for s in sibs if not s.reserve and not s.excluded]
                res = [s for s in sibs if s.reserve and not s.excluded]
                if live:
                    # موجود في الكشف (بمادة أخرى غالبًا): يُحذف التكرار ويظهر تنبيه «مادة مختلفة» على الأصل
                    self.stdout.write(f"تكرار: {r.name} ({r.file_number}) – {r.school.name} → موجود في الكشف: {live[0].subject}")
                    stats["dup"] += 1
                    if apply:
                        r.delete()
                    continue
                if res:
                    s = res[0]
                    self.stdout.write(f"من القاعدة: {r.name} ({r.file_number}) – {r.school.name}")
                    stats["reserve"] += 1
                    if apply:
                        s.reserve, s.from_db_form = False, True
                        s.added_from, s.added_by = r.added_from, r.added_by
                        r.delete()
                        s.save()
                    continue
                src = school_list.get(key)
                kind = "school"
                if not src:
                    src, kind = db_list.get(key), "db"
                if src:
                    row = next((x for x in src if family_for_subject(x.get("subject", "")) == r.family), src[0])
                    self.stdout.write(f"{'في كشف المدرسة' if kind == 'school' else 'في كشف القاعدة'}: {r.name} ({r.file_number}) – {r.school.name}")
                    stats[kind] += 1
                    if apply:
                        r.name = str(row.get("name") or r.name).strip()[:200]
                        r.appointment_year = str(row.get("appointment_year") or r.appointment_year or "").strip()[:10]
                        r.specialization = str(row.get("specialization") or r.specialization or "").strip()[:100]
                        if row.get("sections"):
                            r.sections = int(row.get("sections") or 0)
                        if kind == "school":
                            r.source, r.in_school_list = "school", True
                        else:
                            r.source, r.from_db_form = "db", True
                        r.pending_review = False
                        r.save()
                    continue
                stats["kept"] += 1
            if not apply:
                transaction.set_rollback(True)
        self.stdout.write(self.style.SUCCESS(
            f"تكرار حُذف: {stats['dup']} · من القاعدة: {stats['reserve'] + stats['db']} · "
            f"في كشف المدرسة: {stats['school']} · غير موجود فعلًا بالكشفين (يبقى): {stats['kept']}"
            + ("" if apply else "  (معاينة فقط، أضف --apply للتنفيذ)")
        ))
