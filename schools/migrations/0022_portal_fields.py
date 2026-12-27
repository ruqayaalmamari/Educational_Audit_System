from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("schools", "0021_school_portal_booking"),
    ]

    operations = [
        migrations.AddField(
            model_name="teacherroster",
            name="id_kind",
            field=models.CharField(blank=True, choices=[("file", "الرقم الوظيفي"), ("civil", "الرقم المدني")], max_length=10, verbose_name="نوع الرقم"),
        ),
        migrations.AddField(
            model_name="teacherroster",
            name="school_note",
            field=models.CharField(blank=True, max_length=300, verbose_name="ملاحظة المدرسة"),
        ),
        migrations.AddField(
            model_name="schoolrepresentative",
            name="email",
            field=models.EmailField(blank=True, max_length=254, verbose_name="البريد الإلكتروني"),
        ),
        migrations.AddField(
            model_name="schooldatasubmission",
            name="note",
            field=models.TextField(blank=True, verbose_name="ملاحظات المدرسة"),
        ),
    ]
