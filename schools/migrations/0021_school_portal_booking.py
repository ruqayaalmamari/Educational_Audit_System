from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("schools", "0020_teacher_section_names"),
    ]

    operations = [
        migrations.AddField(
            model_name="schoolvisit",
            name="booked_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="وقت الحجز من المدرسة"),
        ),
        migrations.AddField(
            model_name="schoolvisit",
            name="booked_by",
            field=models.CharField(blank=True, max_length=200, verbose_name="من حجز (من المدرسة)"),
        ),
        migrations.AddField(
            model_name="schoolvisit",
            name="booked_phone",
            field=models.CharField(blank=True, max_length=30, verbose_name="هاتف من حجز"),
        ),
        migrations.CreateModel(
            name="BookingWindow",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("is_open", models.BooleanField(default=False, verbose_name="الحجز مفتوح")),
                ("start_date", models.DateField(blank=True, null=True, verbose_name="بداية فترة الفحص")),
                ("end_date", models.DateField(blank=True, null=True, verbose_name="نهاية فترة الفحص")),
                ("weekdays", models.JSONField(blank=True, default=list, verbose_name="أيام العمل")),
                ("closed_dates", models.TextField(blank=True, verbose_name="أيام مستثناة (تاريخ في كل سطر)")),
                ("max_schools", models.PositiveSmallIntegerField(default=2, verbose_name="أقصى عدد مدارس في اليوم لكل فريق")),
                ("max_teachers", models.PositiveSmallIntegerField(default=40, verbose_name="أقصى عدد معلمين في اليوم لكل فريق")),
                ("note", models.CharField(blank=True, max_length=300, verbose_name="ملاحظة تظهر للمدارس")),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "فترة حجز مواعيد الفحص",
                "verbose_name_plural": "فترة حجز مواعيد الفحص",
            },
        ),
        migrations.CreateModel(
            name="SchoolDataSubmission",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("submitted_at", models.DateTimeField(auto_now_add=True, verbose_name="وقت الإرسال")),
                ("by_name", models.CharField(max_length=200, verbose_name="اسم المُدخِل")),
                ("by_phone", models.CharField(blank=True, max_length=30, verbose_name="هاتف المُدخِل")),
                ("teachers", models.PositiveIntegerField(default=0, verbose_name="عدد المعلمين")),
                ("reps", models.PositiveSmallIntegerField(default=0, verbose_name="عدد الممثلين")),
                ("summary", models.CharField(blank=True, max_length=300, verbose_name="ملخص المقارنة")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="portal_submissions", to="schools.school", verbose_name="المدرسة")),
            ],
            options={
                "verbose_name": "إرسال من بوابة المدارس",
                "verbose_name_plural": "إرسالات بوابة المدارس",
                "ordering": ["-submitted_at"],
            },
        ),
    ]
