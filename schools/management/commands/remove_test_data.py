"""
حذف المدرسة التجريبية القديمة وجميع استماراتها التجريبية.

    python manage.py remove_test_data           ← معاينة
    python manage.py remove_test_data --apply   ← تنفيذ (تذهب المحذوفات إلى سلة المحذوفات)
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from forms_library.models import PhysicsAudit
from schools.models import School

TEST_CODES = ("TEST-PHY-001",)


class Command(BaseCommand):
    help = "حذف المدرسة التجريبية واستماراتها"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")

    def handle(self, apply=False, **opts):
        schools = list(School.objects.filter(code__in=TEST_CODES))
        audits = list(PhysicsAudit.objects.filter(school__in=schools).select_related("school"))
        out = self.stdout.write
        if not schools:
            out("لا توجد مدرسة تجريبية.")
            return
        for s in schools:
            out(f"المدرسة التجريبية: {s.name} ({s.code}) – الفريق {s.team}")
        out(f"الاستمارات التجريبية المرتبطة بها: {len(audits)}")
        for a in audits:
            out(f"  - {a.get_subject_display()} – المعلم: {a.teacher_name or '—'} – {a.visit_date or ''}")
        if not apply:
            out("\nمعاينة فقط. للتنفيذ أضف --apply")
            return
        with transaction.atomic():
            for a in audits:
                a.delete()
            for s in schools:
                s.delete()
        out(self.style.SUCCESS(f"\nتم حذف {len(audits)} استمارة تجريبية و{len(schools)} مدرسة تجريبية (يمكن استرجاعها من سلة المحذوفات خلال 30 يومًا)."))
