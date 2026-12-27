from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("schools", "0022_portal_fields"),
    ]

    operations = [
        migrations.CreateModel(
            name="BookingChange",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("at", models.DateTimeField(auto_now_add=True, verbose_name="الوقت")),
                ("old_date", models.DateField(blank=True, null=True, verbose_name="الموعد السابق")),
                ("new_date", models.DateField(verbose_name="الموعد الجديد")),
                ("by_name", models.CharField(blank=True, max_length=200, verbose_name="اسم من حجز")),
                ("by_phone", models.CharField(blank=True, max_length=30, verbose_name="هاتف من حجز")),
                ("ip", models.CharField(blank=True, max_length=64, verbose_name="عنوان الجهاز")),
                ("emailed_to", models.TextField(blank=True, verbose_name="أُرسل التنبيه إلى")),
                ("email_status", models.CharField(default="pending", max_length=20, verbose_name="حالة البريد")),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="booking_changes", to="schools.school", verbose_name="المدرسة")),
            ],
            options={"verbose_name": "تغيير موعد فحص", "verbose_name_plural": "تغييرات مواعيد الفحص", "ordering": ["-at"]},
        ),
    ]
