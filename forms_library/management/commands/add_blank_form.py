"""
إضافة استمارة فارغة إلى المكتبة (أو تحديثها إن وُجدت بالاسم نفسه).

    python manage.py add_blank_form "ملخص نتائج فحص المدرسة" --category results ^
        --word data\\library_forms\\school_summary_blank.docx --pdf data\\library_forms\\school_summary_blank.pdf
"""

from pathlib import Path

from django.core.files import File
from django.core.management.base import BaseCommand, CommandError

from forms_library.models import BlankForm


class Command(BaseCommand):
    help = "إضافة استمارة فارغة (Word و/أو PDF) إلى المكتبة"

    def add_arguments(self, parser):
        parser.add_argument("name")
        parser.add_argument("--category", default="additional",
                            choices=[c for c, _ in BlankForm.CATEGORY_CHOICES])
        parser.add_argument("--word")
        parser.add_argument("--pdf")

    def handle(self, name, category, word=None, pdf=None, **opts):
        if not word and not pdf:
            raise CommandError("حدّد ملف Word أو PDF على الأقل.")
        form = BlankForm.objects.filter(name=name).first() or BlankForm(name=name)
        form.category = category
        for field, path, ext in (("word_file", word, ".docx"), ("pdf_file", pdf, ".pdf")):
            if not path:
                continue
            p = Path(path)
            if not p.exists():
                raise CommandError(f"الملف غير موجود: {path}")
            old = getattr(form, field)
            if old:
                old.delete(save=False)  # استبدال الملف القديم بدل تكرار نسخه
            with p.open("rb") as fh:
                getattr(form, field).save(p.name, File(fh), save=False)
        form.save()
        self.stdout.write(self.style.SUCCESS(f"أُضيفت «{name}» إلى المكتبة ({form.get_category_display()})."))
