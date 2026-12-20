# المكتبة العامة: بطاقة «الاستمارات الإضافية» (تقارير الفاحص)
# بصيغة Word، ويُنشأ PDF منها تلقائيًا عند العرض أو الطباعة

from pathlib import Path

from django.core.files import File
from django.db import migrations, models


SOURCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "blank_form_sources"
    / "additional"
)

ADDITIONAL_FORMS = [
    (
        "تقرير فاحص بلجنة الفحص والتدقيق النهائي (اختلاف خط الكتابة)",
        "examiner_report_handwriting.docx",
    ),
    (
        "تقرير فاحص بلجنة الفحص والتدقيق النهائي (عدم توفر الأدلة)",
        "examiner_report_no_evidence.docx",
    ),
    (
        "تقرير تكرار ملحوظات على معلم مادة لأكثر من فصل دراسي",
        "repeated_notes_report.docx",
    ),
]


def add_forms(apps, schema_editor):
    BlankForm = apps.get_model("forms_library", "BlankForm")

    for name, file_name in ADDITIONAL_FORMS:
        if BlankForm.objects.filter(name=name, category="additional").exists():
            continue

        source = SOURCE_DIR / file_name
        if not source.is_file():
            continue

        form = BlankForm(name=name, category="additional")
        with source.open("rb") as handle:
            form.word_file.save(file_name, File(handle), save=False)
        form.save()


def remove_forms(apps, schema_editor):
    BlankForm = apps.get_model("forms_library", "BlankForm")
    BlankForm.objects.filter(
        category="additional",
        name__in=[name for name, _f in ADDITIONAL_FORMS],
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("forms_library", "0021_library_documents"),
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
                    ("additional", "الاستمارات الإضافية"),
                ],
                default="general",
                max_length=20,
                verbose_name="المجلد",
            ),
        ),
        migrations.RunPython(add_forms, remove_forms),
    ]
