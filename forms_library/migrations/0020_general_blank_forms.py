# الاستمارات العامة: كشف الحاصلين على صفر، واستمارة غير المستكمل
# (ملفات PDF أصلية، للتحميل والطباعة)

from pathlib import Path

from django.core.files import File
from django.db import migrations


SOURCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "blank_form_sources"
    / "general"
)

GENERAL_FORMS = [
    (
        "كشف الطلبة الحاصلين على درجة (صفر) في التقويم المستمر",
        "zero_grade_students.pdf",
    ),
    (
        "استمارة غير المستكمل لأدوات التقويم المستمر",
        "incomplete_assessment_tools.pdf",
    ),
]


def add_forms(apps, schema_editor):
    BlankForm = apps.get_model("forms_library", "BlankForm")

    for name, file_name in GENERAL_FORMS:
        if BlankForm.objects.filter(name=name, category="general").exists():
            continue

        source = SOURCE_DIR / file_name
        if not source.is_file():
            continue

        form = BlankForm(name=name, category="general")
        with source.open("rb") as handle:
            form.pdf_file.save(file_name, File(handle), save=False)
        form.save()


def remove_forms(apps, schema_editor):
    BlankForm = apps.get_model("forms_library", "BlankForm")
    BlankForm.objects.filter(
        category="general",
        name__in=[name for name, _f in GENERAL_FORMS],
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("forms_library", "0019_applied_blank_forms"),
    ]

    operations = [
        migrations.RunPython(add_forms, remove_forms),
    ]
