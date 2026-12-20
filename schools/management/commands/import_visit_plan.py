"""
استيراد المدارس وخطة الزيارات من ملف JSON (مستخرج من ملف Excel للخطة).

    python manage.py import_visit_plan visit_plan_2026.json           ← معاينة
    python manage.py import_visit_plan visit_plan_2026.json --apply   ← تنفيذ
"""

import json
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from schools.models import School, SchoolVisit


class Command(BaseCommand):
    help = "استيراد المدارس وخطة الزيارات"

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--apply", action="store_true")

    def handle(self, path, apply=False, **opts):
        try:
            with open(path, encoding="utf-8") as fh:
                rows = json.load(fh)
        except OSError as exc:
            raise CommandError(f"تعذّر فتح الملف: {exc}")

        codes = [r["code"] for r in rows]
        if len(codes) != len(set(codes)):
            raise CommandError("يوجد رمز مدرسة مكرر في الملف.")

        existing = {s.code: s for s in School.objects.all()}
        new = [r for r in rows if r["code"] not in existing]
        moved = [r for r in rows if r["code"] in existing and existing[r["code"]].team != r["team"]]
        out = self.stdout.write
        out(f"مدارس الخطة: {len(rows)}")
        for t in (1, 2, 3, 4):
            out(f"  الفريق {t}: {sum(1 for r in rows if r['team'] == t)} مدرسة")
        out(f"مدارس جديدة: {len(new)} | موجودة: {len(rows) - len(new)} | تغيّر فريقها: {len(moved)}")
        others = [s for c, s in existing.items() if c not in set(codes)]
        if others:
            out("مدارس في الموقع ليست في الخطة (لن تُحذف):")
            for s in others:
                out(f"  - {s.name} ({s.code}) – الفريق {s.team}")

        if not apply:
            out("\nمعاينة فقط. للتنفيذ أضف --apply")
            return

        with transaction.atomic():
            for r in rows:
                school = existing.get(r["code"]) or School(code=r["code"])
                school.name = r["name"]
                school.team = r["team"]
                school.wilayat = r.get("wilayat", "")
                school.school_type = r.get("type", "")
                if not school.directorate:
                    school.directorate = "مسقط"
                school.save()
                SchoolVisit.objects.update_or_create(
                    school=school,
                    defaults={
                        "team": r["team"],
                        "visit_date": date.fromisoformat(r["date"]),
                        "location": r.get("location", ""),
                        "order": r.get("order", 0),
                    },
                )
        out(self.style.SUCCESS(f"\nتم استيراد {len(rows)} مدرسة وخطة زياراتها."))
