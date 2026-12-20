from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("forms_library", "0025_teacher_signature"),
    ]

    operations = [
        migrations.AddField(
            model_name="physicsaudit",
            name="examiner_signed_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="تاريخ توقيع الفاحص"),
        ),
    ]
