from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("dashboard", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ZeroGradeStudent",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("team", models.IntegerField(verbose_name="الفريق")),
                ("academic_year", models.CharField(max_length=20, verbose_name="العام الدراسي")),
                ("semester", models.CharField(max_length=10, verbose_name="الفصل الدراسي")),
                ("school_name", models.CharField(blank=True, max_length=255, verbose_name="اسم المدرسة")),
                ("seat_number", models.CharField(blank=True, max_length=30, verbose_name="رقم الجلوس")),
                ("student_name", models.CharField(max_length=255, verbose_name="اسم الطالب")),
                ("subject", models.CharField(blank=True, max_length=150, verbose_name="المادة")),
                ("reason", models.TextField(blank=True, verbose_name="الأسباب")),
                ("source", models.CharField(choices=[("file", "ملف مرفوع"), ("manual", "إدخال يدوي")], default="manual", max_length=10, verbose_name="المصدر")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="تاريخ الإضافة")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL, verbose_name="أضافه")),
            ],
            options={
                "verbose_name": "طالب حاصل على صفر",
                "verbose_name_plural": "الطلبة الحاصلون على صفر",
                "ordering": ["school_name", "id"],
            },
        ),
    ]
