"""
استيراد كشف طلبة الصف الثاني عشر (حكومي وخاص) للتعبئة التلقائية في الاستمارات.

    python manage.py import_students students_2026.json            (معاينة)
    python manage.py import_students students_2026.json --apply    (استبدال الكشف كاملًا)
    python manage.py import_students Students.xlsx --apply         (من ملف Excel مباشرة بكل أعمدته)

يُخزَّن فقط ما تحتاجه الاستمارات: رقم الطالب، الاسم، المدرسة، الصف، الشعبة، المسار.
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = "استيراد كشف الطلبة من ملف JSON"

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--year", default="2026")

    def handle(self, path, apply=False, year="2026", **opts):
        from schools.models import School, Student

        p = Path(path)
        if not p.is_file():
            raise CommandError(f"الملف غير موجود: {p}")
        if p.suffix.lower() in (".xlsx", ".xlsm"):
            from schools import students as S

            found, skipped = S.parse_students(S.read_workbook(p.read_bytes()))
            self.stdout.write(f"الطلبة في الملف: {len(found)} · صفوف متجاهلة: {skipped}")
            if not apply:
                self.stdout.write(self.style.WARNING("معاينة فقط. للتنفيذ أضف --apply"))
                return
            res = S.import_students(found, year=year)
            self.stdout.write(self.style.SUCCESS(f"✔ تم استيراد {res['imported']} طالبًا بكل أعمدة الكشف."))
            if res["unmatched"]:
                self.stdout.write(self.style.WARNING("مدارس غير موجودة في النظام: " + " · ".join(
                    f"{c} {n}" for c, n in res["unmatched"].items())))
            return
        rows = json.loads(p.read_text(encoding="utf-8"))
        schools = {s.code.strip(): s for s in School.objects.all()}

        objs, seen, unmatched = [], set(), {}
        for r in rows:
            sid = str(r.get("id", "")).strip()
            if not sid or sid in seen:
                continue
            seen.add(sid)
            code = str(r.get("school_code", "")).strip()
            school = schools.get(code)
            if school is None:
                unmatched[code] = r.get("school", "")
            objs.append(Student(
                school=school, school_code=code, school_name=r.get("school", "")[:255],
                student_id=sid, serial_no=str(r.get("serial", ""))[:30], name=r.get("name", "")[:255],
                gender=r.get("gender", "")[:10], grade=r.get("grade", "")[:50],
                section=str(r.get("section", ""))[:50], track=r.get("track", "")[:100],
                is_private=bool(r.get("private")), academic_year=year,
            ))

        linked = sum(1 for o in objs if o.school_id)
        self.stdout.write(f"الطلبة في الملف: {len(objs)} · مرتبطون بمدارس النظام: {linked}")
        if unmatched:
            self.stdout.write(self.style.WARNING(
                "مدارس في الكشف غير موجودة في النظام (يبقى طلبتها قابلين للبحث بالاسم): "
                + " · ".join(f"{c} {n}" for c, n in unmatched.items())))
        if not apply:
            self.stdout.write(self.style.WARNING("معاينة فقط. للتنفيذ أضف --apply"))
            return
        with transaction.atomic():
            Student.objects.all().delete()
            Student.objects.bulk_create(objs, batch_size=1000)
        self.stdout.write(self.style.SUCCESS(f"✔ تم استيراد {len(objs)} طالبًا."))
