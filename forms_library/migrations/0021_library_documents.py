# المكتبة العامة: مجلد جديد للوثائق (الضوابط والموجهات)
# مع إضافة وثيقتين للعرض والطباعة

from pathlib import Path

from django.core.files import File
from django.db import migrations, models


SOURCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "blank_form_sources"
    / "library"
)

LIBRARY_DOCUMENTS = [
    (
        "ضوابط الفحص والتدقيق النهائي لمواد دبلوم التعليم العام – نوفمبر 2025م",
        "final_audit_regulations_2025.pdf",
    ),
    (
        "موجهات أعمال الفحص والتدقيق النهائي للصف الثاني عشر",
        "final_audit_guidelines_grade12.pdf",
    ),
]


def add_documents(apps, schema_editor):
    BlankForm = apps.get_model("forms_library", "BlankForm")

    for name, file_name in LIBRARY_DOCUMENTS:
        if BlankForm.objects.filter(name=name, category="library").exists():
            continue

        source = SOURCE_DIR / file_name
        if not source.is_file():
            continue

        document = BlankForm(name=name, category="library")
        with source.open("rb") as handle:
            document.pdf_file.save(file_name, File(handle), save=False)
        document.save()


def remove_documents(apps, schema_editor):
    BlankForm = apps.get_model("forms_library", "BlankForm")
    BlankForm.objects.filter(
        category="library",
        name__in=[name for name, _f in LIBRARY_DOCUMENTS],
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("forms_library", "0020_general_blank_forms"),
    ]

    operations = [
        migrations.AlterField(
            model_name="blankform",
            name="category",
            field=models.CharField(
                choices=[
                    ("general", "الاستمارات العامة"),
                    ("applied", "العلوم التطبيقية"),
                    ("humanities", "العلوم الإنسانية"),
                    ("library", "المكتبة العامة (الضوابط والموجهات)"),
                ],
                default="general",
                max_length=20,
                verbose_name="المجلد",
            ),
        ),
        migrations.RunPython(add_documents, remove_documents),
    ]
