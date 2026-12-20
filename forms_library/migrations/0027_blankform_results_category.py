from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("forms_library", "0026_examiner_signed_at"),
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
                    ("results", "استمارات النتائج"),
                ],
                default="general",
                max_length=20,
                verbose_name="المجلد",
            ),
        ),
    ]
