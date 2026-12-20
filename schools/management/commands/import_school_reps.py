"""
استيراد ممثلي المدارس (الممثل الأول والثاني) من ملف JSON.

    python manage.py import_school_reps school_representatives_2026.json            (معاينة)
    python manage.py import_school_reps school_representatives_2026.json --apply    (تنفيذ)
تُستبدل قائمة ممثلي كل مدرسة واردة في الملف.
"""

import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from schools.models import School, SchoolRepresentative


class Command(BaseCommand):
    help = "استيراد ممثلي المدارس"

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--apply", action="store_true")

    def handle(self, path, apply=False, **opts):
        p = Path(path)
        if not p.exists():
            raise CommandError(f"الملف غير موجود: {path}")
        rows = json.loads(p.read_text(encoding="utf-8"))["rows"]
        schools = {s.code: s for s in School.objects.all()}
        by_school, missing = {}, set()
        for r in rows:
            s = schools.get(str(r.get("code", "")).strip())
            if s is None:
                missing.add(f"{r.get('school')} ({r.get('code')})")
                continue
            by_school.setdefault(s, []).append(r)
        self.stdout.write(f"الممثلون: {sum(len(v) for v in by_school.values())} في {len(by_school)} مدرسة")
        for m in sorted(missing):
            self.stdout.write(self.style.WARNING(f"  مدرسة غير موجودة: {m}"))
        if not apply:
            self.stdout.write(self.style.NOTICE("معاينة فقط. أعد التشغيل مع --apply للتنفيذ."))
            return
        with transaction.atomic():
            for s, items in by_school.items():
                SchoolRepresentative.objects.filter(school=s).delete()
                for r in items:
                    SchoolRepresentative.objects.create(
                        school=s, order=int(r.get("order") or 1), name=str(r["name"])[:200],
                        job_title=str(r.get("job_title") or "")[:150], phone=str(r.get("phone") or "")[:30],
                    )
        self.stdout.write(self.style.SUCCESS("تم استيراد ممثلي المدارس."))
