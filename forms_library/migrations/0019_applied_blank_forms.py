# إضافة الاستمارات الأصلية (غير المعبأة) لمواد العلوم التطبيقية
# إلى مكتبة الاستمارات (Word، وتُنشأ نسخة PDF تلقائيًا عند أول طلب)

from pathlib import Path

from django.core.files import File
from django.db import migrations


SOURCE_DIR = (
    Path(__file__).resolve().parents[1]
    / "blank_form_sources"
    / "applied"
)

# (اسم الاستمارة، اسم الملف)
APPLIED_FORMS = [
    ("الفيزياء", "physics.docx"),
    ("الكيمياء", "chemistry.docx"),
    ("الأحياء", "biology.docx"),
    ("العلوم البيئية", "environmental_science.docx"),
    ("الرياضيات المتقدمة", "advanced_math.docx"),
    ("الرياضيات الأساسية", "basic_math.docx"),
    ("تقنية المعلومات", "ict.docx"),
    ("الفيزياء – ثنائي اللغة (Physics)", "physics_bilingual.docx"),
    ("الكيمياء – ثنائي اللغة (Chemistry)", "chemistry_bilingual.docx"),
    ("الأحياء – ثنائي اللغة (Biology)", "biology_bilingual.docx"),
    (
        "الرياضيات المتقدمة – ثنائي اللغة (Advanced Mathematics)",
        "advanced_math_bilingual.docx",
    ),
    (
        "الرياضيات الأساسية – ثنائي اللغة (Basic Mathematics)",
        "basic_math_bilingual.docx",
    ),
    (
        "تقنية المعلومات والاتصالات – ثنائي اللغة (ICT)",
        "ict_bilingual.docx",
    ),
]


def add_forms(apps, schema_editor):
    BlankForm = apps.get_model("forms_library", "BlankForm")

    for name, file_name in APPLIED_FORMS:
        if BlankForm.objects.filter(name=name, category="applied").exists():
            continue

        source = SOURCE_DIR / file_name
        if not source.is_file():
            continue

        form = BlankForm(name=name, category="applied")
        with source.open("rb") as handle:
            form.word_file.save(file_name, File(handle), save=False)
        form.save()


def remove_forms(apps, schema_editor):
    BlankForm = apps.get_model("forms_library", "BlankForm")
    BlankForm.objects.filter(
        category="applied",
        name__in=[name for name, _f in APPLIED_FORMS],
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("forms_library", "0018_rename_blank_forms"),
    ]

    operations = [
        migrations.RunPython(add_forms, remove_forms),
    ]
