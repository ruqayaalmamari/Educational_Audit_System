"""
تحديث الاستمارات الرسمية للعام الدراسي 2026/2027م:

1) إنشاء ملفات PDF لكل استمارات Word في المجلد (باستخدام برنامج Word على الجهاز).
2) استبدال الاستمارات الفارغة في «المكتبة» بالنسخ الجديدة (Word وPDF)،
   وإضافة الاستمارات الجديدة (الاقتصاد، دراسات الأعمال، الفرنسية، الألمانية، الصينية،
   كشف الطلبة المعدلة درجاتهم)، وتحديث ملف ضوابط الفحص والتدقيق.

    python manage.py update_forms_2026 "C:\\Educational_Audit_Data\\استمارات_2026_2027"          (معاينة)
    python manage.py update_forms_2026 "C:\\Educational_Audit_Data\\استمارات_2026_2027" --apply  (تنفيذ)
"""

import os
import re
from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

from forms_library.models import BlankForm

# اسم الملف (دون الامتداد) ← (اسم الاستمارة في المكتبة، المجلد، اسم الملف المحفوظ، أسماء قديمة يُبحث بها)
LIBRARY = {
    "الفيزياء": ("الفيزياء", "applied", "physics", ()),
    "الكيمياء": ("الكيمياء", "applied", "chemistry", ()),
    "الأحياء": ("الأحياء", "applied", "biology", ()),
    "العلوم البيئية": ("العلوم البيئية", "applied", "environmental_science", ()),
    "الرياضيات المتقدمة": ("الرياضيات المتقدمة", "applied", "advanced_math", ()),
    "الرياضيات الأساسية": ("الرياضيات الأساسية", "applied", "basic_math", ()),
    "تقنية المعلومات": ("تقنية المعلومات", "applied", "ict", ()),
    "الفيزياء - ثنائية اللغة": ("الفيزياء – ثنائي اللغة (Physics)", "applied", "physics_bilingual", ()),
    "الكيمياء - ثنائية اللغة": ("الكيمياء – ثنائي اللغة (Chemistry)", "applied", "chemistry_bilingual", ()),
    "الأحياء - ثنائية اللغة": ("الأحياء – ثنائي اللغة (Biology)", "applied", "biology_bilingual", ()),
    "الرياضيات المتقدمة - ثنائية اللغة": ("الرياضيات المتقدمة – ثنائي اللغة (Advanced Mathematics)", "applied", "advanced_math_bilingual", ()),
    "الرياضيات الأساسية - ثنائية اللغة": ("الرياضيات الأساسية – ثنائي اللغة (Basic Mathematics)", "applied", "basic_math_bilingual", ()),
    "تقنية المعلومات وتكنولوجيا الاتصالات- ثنائية اللغة": ("تقنية المعلومات والاتصالات – ثنائي اللغة (ICT)", "applied", "ict_bilingual", ()),
    "الاقتصاد - ثنائية اللغة": ("الاقتصاد – ثنائي اللغة (Economics)", "applied", "economics_bilingual", ()),
    "دراسات الأعمال- ثنائية اللغة": ("دراسات الأعمال – ثنائي اللغة (Business Studies)", "applied", "business_studies_bilingual", ()),
    "اللغة العربية": ("اللغة العربية", "humanities", "arabic_language", ()),
    "التربية الإسلامية": ("التربية الإسلامية", "humanities", "islamic_education", ()),
    "الدراسات الاجتماعية (هذا وطني)": ("الدراسات الاجتماعية (هذا وطني)", "humanities", "social_studies", ()),
    "العالم من حولي": ("التاريخ (العالم من حولي)", "humanities", "history", ()),
    "الجغرافيا والتقنيات الحديثة": ("الجغرافيا والتقنيات الحديثة", "humanities", "geography", ()),
    "الفنون التشكيلية": ("الفنون التشكيلية", "humanities", "fine_arts", ()),
    "المهارات الموسيقية": ("المهارات الموسيقية", "humanities", "music", ()),
    "الرياضة المدرسية": ("الرياضة المدرسية", "humanities", "school_sports", ()),
    "ENGLISH BILINGUAL": ("اللغة الإنجليزية – ثنائي اللغة (Bilingual)", "humanities", "english_bilingual", ()),
    "ENGLISH CORE - MONOLINGUAL": ("اللغة الإنجليزية – الأساسية (Core)", "humanities", "english_core", ()),
    "ENGLISH ELECTIVE": ("اللغة الإنجليزية – الاختيارية (Elective)", "humanities", "english_elective", ()),
    "FRENCH": ("اللغة الفرنسية (Français)", "humanities", "french", ()),
    "GERMAN": ("اللغة الألمانية (Deutsch)", "humanities", "german", ()),
    "中文 选修": ("اللغة الصينية (中文)", "humanities", "chinese", ()),
    "كشف تعديل الدرجات": ("كشف أسماء الطلبة المعدلة درجاتهم في الفحص والتدقيق النهائي", "results", "adjusted_students_blank", ()),
    "تقرير رئيس الفريق": ("التقرير الختامي لرئيس فريق الفحص والتدقيق النهائي", "results", "final_report_blank", ()),
}
REGULATIONS_NAME = "ضوابط الفحص والتدقيق النهائي لمواد دبلوم التعليم العام – ديسمبر 2026م"
REGULATIONS_OLD = ("ضوابط الفحص والتدقيق النهائي لمواد دبلوم التعليم العام – نوفمبر 2025م",)


def _stem(path):
    return re.sub(r"[\u200e\u200f\u202a-\u202e]", "", Path(path).stem).strip()


def _pdf_target(docx):
    """ملف PDF في المجلد المقابل (Word استمارات … ← PDF استمارات …) أو في المجلد نفسه."""
    parent = docx.parent
    m = re.match(r"(?i)^word(\s.*)$", parent.name)
    folder = parent.parent / ("PDF" + m.group(1)) if m else parent
    return folder / (docx.stem + ".pdf")


class Command(BaseCommand):
    help = "تحويل استمارات 2026/2027م إلى PDF وتحديث المكتبة بها"

    def add_arguments(self, parser):
        parser.add_argument("folder")
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--skip-pdf", action="store_true", help="عدم إعادة إنشاء ملفات PDF")

    def handle(self, folder, apply=False, skip_pdf=False, **opts):
        from forms_library.views import convert_word_to_pdf

        root = Path(folder)
        if not root.is_dir():
            raise CommandError(f"المجلد غير موجود: {folder}")
        docs = sorted(p for p in root.rglob("*.docx") if not p.name.startswith("~$"))
        self.stdout.write(f"عدد ملفات Word: {len(docs)}")

        # 1) PDF
        pdfs = {}
        for d in docs:
            target = _pdf_target(d)
            pdfs[_stem(d)] = target
            if skip_pdf or not apply:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                convert_word_to_pdf(str(d.resolve()), str(target.resolve()))
                self.stdout.write(f"  PDF ✓ {target.name}")
            except Exception as e:  # noqa: BLE001
                self.stdout.write(self.style.WARNING(f"  PDF ✗ {d.name}: {e}"))

        # 2) المكتبة
        done, missing = 0, []
        for d in docs:
            key = _stem(d)
            if key not in LIBRARY:
                missing.append(d.name)
                continue
            name, category, slug, old_names = LIBRARY[key]
            form = (BlankForm.objects.filter(name=name).first()
                    or BlankForm.objects.filter(name__in=old_names).first())
            action = "تحديث" if form else "إضافة"
            self.stdout.write(f"  {action}: {name}")
            if not apply:
                continue
            form = form or BlankForm(name=name, category=category)
            form.name = name
            self._put(form, "word_file", d, slug + ".docx")
            pdf = pdfs.get(key)
            if pdf and pdf.exists():
                self._put(form, "pdf_file", pdf, slug + ".pdf")
            form.save()
            done += 1

        # 3) ملف الضوابط
        regs = sorted(root.rglob("ضوابط*.pdf"))
        if regs:
            form = (BlankForm.objects.filter(name=REGULATIONS_NAME).first()
                    or BlankForm.objects.filter(name__in=REGULATIONS_OLD).first())
            self.stdout.write(f"  {'تحديث' if form else 'إضافة'}: {REGULATIONS_NAME}")
            if apply:
                form = form or BlankForm(category="library")
                form.name = REGULATIONS_NAME
                self._put(form, "pdf_file", regs[0], "final_audit_regulations_2026.pdf")
                form.save()

        if missing:
            self.stdout.write(self.style.WARNING("ملفات لم تُربط بالمكتبة: " + "، ".join(missing)))
        if apply:
            self.stdout.write(self.style.SUCCESS(f"تم: حُدّثت/أُضيفت {done} استمارة في المكتبة."))
        else:
            self.stdout.write(self.style.WARNING("معاينة فقط. أضف --apply للتنفيذ."))

    @staticmethod
    def _put(form, field, path, filename):
        old = getattr(form, field)
        if old:
            try:
                old.delete(save=False)
            except OSError:
                pass
        with open(path, "rb") as fh:
            getattr(form, field).save(filename, File(fh), save=False)
