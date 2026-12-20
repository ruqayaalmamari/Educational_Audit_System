from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("dashboard", "0007_message"),
    ]

    operations = [
        migrations.CreateModel(
            name="ReportSignoff",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("report", models.CharField(max_length=40, verbose_name="الكشف")),
                ("team", models.IntegerField(verbose_name="الفريق")),
                ("academic_year", models.CharField(max_length=20, verbose_name="العام الدراسي")),
                ("semester", models.CharField(max_length=10, verbose_name="الفصل الدراسي")),
                ("signatures", models.JSONField(blank=True, default=dict, verbose_name="التواقيع")),
                ("fingerprint", models.CharField(blank=True, max_length=120, verbose_name="بصمة البيانات")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="آخر تحديث")),
            ],
            options={
                "verbose_name": "اعتماد كشف",
                "verbose_name_plural": "اعتماد الكشوف",
                "constraints": [models.UniqueConstraint(fields=("report", "team", "academic_year", "semester"), name="unique_report_signoff")],
            },
        ),
    ]
