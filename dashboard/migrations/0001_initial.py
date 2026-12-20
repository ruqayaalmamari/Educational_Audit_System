from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="FinalReport",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("school_type", models.CharField(choices=[("government", "المدارس الحكومية"), ("private", "المدارس الخاصة")], max_length=20, verbose_name="نوع المدارس")),
                ("academic_year", models.CharField(max_length=20, verbose_name="العام الدراسي")),
                ("semester", models.CharField(max_length=10, verbose_name="الفصل الدراسي")),
                ("difficulties", models.JSONField(blank=True, default=list, verbose_name="الصعوبات والمقترحات")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="آخر تحديث")),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL, verbose_name="آخر من حدّث")),
            ],
            options={
                "verbose_name": "التقرير الختامي لرئيس الفريق",
                "verbose_name_plural": "التقارير الختامية لرؤساء الفرق",
                "constraints": [models.UniqueConstraint(fields=("school_type", "academic_year", "semester"), name="unique_final_report_period")],
            },
        ),
    ]
