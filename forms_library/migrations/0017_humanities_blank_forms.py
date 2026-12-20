# إضافة الاستمارات الأصلية (غير المعبأة) لمواد العلوم الإنسانية
# إلى مكتبة الاستمارات، ليحمّلها أي عضو بصيغة Word
# (وتُنشأ نسخة PDF تلقائيًا عند أول طلب تحميل لها)

from pathlib import Path

from django.core.files import File
from django.db import migrations


TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "word_templates"

# (اسم الاستمارة، ملف القالب، اسم الملف المحفوظ)
HUMANITIES_FORMS = [
    ("استمارة الفحص والتدقيق – اللغة العربية",
     "arabic_language_ar.docx", "arabic_language.docx"),
    ("استمارة الفحص والتدقيق – التربية الإسلامية",
     "islamic_education_ar.docx", "islamic_education.docx"),
    ("استمارة الفحص والتدقيق – الدراسات الاجتماعية (هذا وطني)",
     "social_studies_ar.docx", "social_studies.docx"),
    ("استمارة الفحص والتدقيق – التاريخ (العالم من حولي)",
     "history_ar.docx", "history.docx"),
    ("استمارة الفحص والتدقيق – الجغرافيا والتقنيات الحديثة",
     "geography_ar.docx", "geography.docx"),
    ("استمارة الفحص والتدقيق – الفنون التشكيلية",
     "fine_arts_ar.docx", "fine_arts.docx"),
    ("استمارة الفحص والتدقيق – المهارات الموسيقية",
     "music_ar.docx", "music.docx"),
    ("استمارة الفحص والتدقيق – الرياضة المدرسية",
     "school_sports_ar.docx", "school_sports.docx"),
    ("Moderation Form – English 'Bilingual'",
     "english_bilingual_en.docx", "english_bilingual.docx"),
    ("Moderation Form – English 'Core'/Monolingual",
     "english_core_en.docx", "english_core.docx"),
    ("Moderation Form – English 'Elective'",
     "english_elective_en.docx", "english_elective.docx"),
]


def add_forms(apps, schema_editor):
    BlankForm = apps.get_model("forms_library", "BlankForm")

    for name, template, stored_name in HUMANITIES_FORMS:
        if BlankForm.objects.filter(name=name).exists():
            continue

        source = TEMPLATES_DIR / template
        if not source.is_file():
            continue

        form = BlankForm(name=name, category="humanities")
        with source.open("rb") as handle:
            form.word_file.save(stored_name, File(handle), save=False)
        form.save()


def remove_forms(apps, schema_editor):
    BlankForm = apps.get_model("forms_library", "BlankForm")
    BlankForm.objects.filter(
        name__in=[name for name, _t, _s in HUMANITIES_FORMS]
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("forms_library", "0016_humanities_subject_forms"),
    ]

    operations = [
        migrations.RunPython(add_forms, remove_forms),
    ]
