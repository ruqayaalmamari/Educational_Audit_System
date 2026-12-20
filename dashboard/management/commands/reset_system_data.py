"""
تصفية بيانات النظام ليبدأ نظيفًا (مع نسخة احتياطية من قاعدة البيانات قبل أي حذف).

يُحذف:
  • استمارات الفحص والتدقيق وكل ما يرتبط بها (حالات التعديل، الاعتماد، الإرجاع، المراجعات)،
    والتقارير الختامية وتواقيع الكشوف، وسلة المحذوفات.
  • كشوف المعلمين بكل الإضافات والتعديلات، ثم يُعاد استيراد كشف القاعدة وكشوف المدارس الأصلية.
  • الحاصلون على صفر، استمارات غير المستكمل، كشوف استلام المواد، وأعداد الطلبة والكشوف المعدلة.
  • رسائل البريد الداخلي، منشورات النقاش، وسجل العمليات.

يبقى: الحسابات والأعضاء والتواقيع والمدارس وخطة الزيارات وممثلو المدارس والمكتبة.

    python manage.py reset_system_data            (معاينة الأعداد فقط)
    python manage.py reset_system_data --apply    (التنفيذ)
"""

import shutil
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connection, transaction


class Command(BaseCommand):
    help = "تصفية الاستمارات والكشوف والبريد والسجل ليبدأ النظام نظيفًا"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--gov", default=str(Path(settings.BASE_DIR) / "data" / "teacher_roster_gov_2026.json"))
        parser.add_argument("--schools", default=str(Path(settings.BASE_DIR) / "data" / "teacher_roster_schools_2026.json"))

    def handle(self, apply=False, gov=None, schools=None, **opts):
        from dashboard.models import (
            ActivityLog, DeletedRecord, FinalReport, ForumPost, ForumRead, IncompleteSignature,
            IncompleteToolsForm, Message, ReportSignoff, ZeroGradeStudent,
        )
        from forms_library.models import AuditReview, PhysicsAudit, PhysicsGradeAdjustment
        from schools.models import MaterialsReceipt, SchoolYearInfo, Student, TeacherRoster

        groups = [
            ("استمارات الفحص والتدقيق", [PhysicsGradeAdjustment, AuditReview, PhysicsAudit, FinalReport, ReportSignoff]),
            ("كشوف المعلمين (يُعاد استيرادها)", [TeacherRoster]),
            ("الصفر وغير المستكمل والمواد والملخص", [IncompleteSignature, IncompleteToolsForm, ZeroGradeStudent,
                                                      MaterialsReceipt, SchoolYearInfo]),
            ("البريد والنقاش", [Message, ForumRead, ForumPost]),
            ("سلة المحذوفات وسجل العمليات", [DeletedRecord, ActivityLog]),
        ]
        for title, models in groups:
            self.stdout.write(f"• {title}: " + " · ".join(
                f"{m._meta.verbose_name_plural} {m.objects.count()}" for m in models))

        new_students = Student.objects.filter(source="form")
        self.stdout.write(f"• الطلبة المضافون من الاستمارات (غير الموجودين في الكشف): {new_students.count()}")

        for p in (gov, schools):
            if not Path(p).is_file():
                self.stdout.write(self.style.WARNING(f"⚠ لم أجد ملف الكشف: {p} (لن تُستورد الكشوف بدونه)"))

        if not apply:
            self.stdout.write(self.style.WARNING("معاينة فقط. للتنفيذ أضف --apply"))
            return
        if not (Path(gov).is_file() and Path(schools).is_file()):
            self.stdout.write(self.style.ERROR("✖ أُلغي التنفيذ: ملفا الكشوف مطلوبان لإعادة بناء كشوف المعلمين. لم يُحذف شيء."))
            return

        # نسخة احتياطية من قاعدة البيانات قبل الحذف
        db = settings.DATABASES["default"]
        if db["ENGINE"].endswith("sqlite3"):
            src = Path(db["NAME"])
            dst = src.with_name(f"{src.stem}_backup_before_reset_{datetime.now():%Y%m%d_%H%M%S}{src.suffix}")
            connection.close()
            shutil.copy2(src, dst)
            self.stdout.write(self.style.SUCCESS(f"✔ نسخة احتياطية: {dst}"))

        with transaction.atomic():
            Student.objects.filter(source="form").delete()
            for _title, models in groups:
                for m in models:
                    m.objects.all().delete()
            # ما قد تُنشئه عمليات الحذف نفسها في السلة والسجل
            DeletedRecord.objects.all().delete()
            ActivityLog.objects.all().delete()

        # إعادة الكشوف الأصلية: القاعدة أولًا ثم كشوف المدارس
        if Path(gov).is_file():
            call_command("import_teacher_roster", gov, "--source", "db", "--apply")
        if Path(schools).is_file():
            call_command("import_teacher_roster", schools, "--source", "school", "--apply")
        ActivityLog.objects.all().delete()
        Message.objects.all().delete()  # أي رسائل تلقائية أثناء الاستيراد

        self.stdout.write(self.style.SUCCESS("✔ تمت التصفية، والنظام جاهز من جديد. أعد تشغيل الخادم."))
