from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("dashboard", "0002_zerogradestudent"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ActivityLog",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="الوقت")),
                ("username", models.CharField(blank=True, max_length=150, verbose_name="اسم المستخدم")),
                ("action", models.CharField(choices=[("create", "إضافة"), ("update", "تعديل"), ("delete", "حذف"), ("restore", "استرجاع"), ("purge", "حذف نهائي"), ("login", "دخول"), ("logout", "خروج"), ("login_failed", "محاولة دخول فاشلة")], db_index=True, max_length=20, verbose_name="العملية")),
                ("target_type", models.CharField(blank=True, max_length=100, verbose_name="النوع")),
                ("target_id", models.CharField(blank=True, max_length=50, verbose_name="المعرّف")),
                ("description", models.TextField(blank=True, verbose_name="التفاصيل")),
                ("team", models.IntegerField(blank=True, null=True, verbose_name="الفريق")),
                ("ip", models.CharField(blank=True, max_length=64, verbose_name="عنوان الجهاز")),
                ("user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="activity_logs", to=settings.AUTH_USER_MODEL, verbose_name="المستخدم")),
            ],
            options={
                "verbose_name": "عملية",
                "verbose_name_plural": "سجل العمليات",
                "ordering": ["-created_at", "-id"],
            },
        ),
        migrations.CreateModel(
            name="DeletedRecord",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("deleted_at", models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="وقت الحذف")),
                ("deleted_by_name", models.CharField(blank=True, max_length=150, verbose_name="اسم من حذفه")),
                ("target_type", models.CharField(max_length=100, verbose_name="النوع")),
                ("model_label", models.CharField(max_length=100)),
                ("object_id", models.CharField(max_length=50)),
                ("description", models.TextField(blank=True, verbose_name="الوصف")),
                ("team", models.IntegerField(blank=True, null=True, verbose_name="الفريق")),
                ("related_count", models.PositiveIntegerField(default=0, verbose_name="عناصر مرتبطة")),
                ("data", models.TextField()),
                ("restored_at", models.DateTimeField(blank=True, null=True, verbose_name="وقت الاسترجاع")),
                ("deleted_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL, verbose_name="حذفه")),
                ("restored_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL, verbose_name="استرجعه")),
            ],
            options={
                "verbose_name": "عنصر محذوف",
                "verbose_name_plural": "سلة المحذوفات",
                "ordering": ["-deleted_at", "-id"],
            },
        ),
    ]
