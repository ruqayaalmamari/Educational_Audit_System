# حذف عبارة "استمارة الفحص والتدقيق" من أسماء الاستمارات الأصلية
# والاكتفاء باسم المادة

from django.db import migrations


PREFIX = "استمارة الفحص والتدقيق – "

ENGLISH_NAMES = {
    "Moderation Form – English 'Bilingual'":
        "اللغة الإنجليزية – ثنائي اللغة (Bilingual)",
    "Moderation Form – English 'Core'/Monolingual":
        "اللغة الإنجليزية – الأساسية (Core)",
    "Moderation Form – English 'Elective'":
        "اللغة الإنجليزية – الاختيارية (Elective)",
}


def rename(apps, schema_editor):
    BlankForm = apps.get_model("forms_library", "BlankForm")

    for form in BlankForm.objects.all():
        new_name = ENGLISH_NAMES.get(form.name)

        if new_name is None and form.name.startswith(PREFIX):
            new_name = form.name[len(PREFIX):]

        if new_name and new_name != form.name:
            form.name = new_name
            form.save(update_fields=["name"])


class Migration(migrations.Migration):

    dependencies = [
        ("forms_library", "0017_humanities_blank_forms"),
    ]

    operations = [
        migrations.RunPython(rename, migrations.RunPython.noop),
    ]
