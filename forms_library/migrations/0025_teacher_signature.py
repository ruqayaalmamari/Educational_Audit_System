from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("forms_library", "0024_audit_returns"),
    ]

    operations = [
        migrations.AddField(
            model_name="physicsaudit",
            name="teacher_signature",
            field=models.BinaryField(blank=True, null=True, verbose_name="توقيع المعلم الإلكتروني"),
        ),
        migrations.AddField(
            model_name="physicsaudit",
            name="teacher_signed_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="تاريخ توقيع المعلم"),
        ),
    ]
