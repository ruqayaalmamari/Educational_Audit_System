"""توحيد نصوص أسباب تعديل الدرجات مع استمارات العام الدراسي 2026/2027م وضوابط الفحص والتدقيق."""

from django.db import migrations

REASONS = {
    1: "وجود خطأ في نقل الدرجة من أداة التقويم إلى سجل درجات المعلم",
    2: "وجود خطأ في رصد الدرجة في البوابة التعليمية",
    3: "وجود خطأ في التصحيح / التقدير",
    4: "وجود خطأ في جمع الدرجات في: أداة التقويم أو سجل درجات المعلم",
    5: "وجود خطأ في جبر درجة المجموع",
    6: "عدم توفر الدليل على أعمال الطلبة",
}


def forwards(apps, schema_editor):
    Reason = apps.get_model("forms_library", "GradeAdjustmentReason")
    for number, text in REASONS.items():
        obj = Reason.objects.filter(number=number).first()
        if obj is None:
            Reason.objects.create(number=number, description=text, is_active=True)
        elif obj.description != text:
            obj.description = text
            obj.save(update_fields=["description"])


class Migration(migrations.Migration):

    dependencies = [
        ("forms_library", "0029_academic_year_format"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
