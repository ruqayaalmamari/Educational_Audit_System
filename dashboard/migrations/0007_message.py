from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("dashboard", "0006_forum"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Message",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("group", models.CharField(blank=True, db_index=True, max_length=40, verbose_name="مجموعة الإرسال")),
                ("subject", models.CharField(max_length=200, verbose_name="الموضوع")),
                ("body", models.TextField(verbose_name="النص")),
                ("attachment", models.FileField(blank=True, upload_to="mail/%Y/%m/", verbose_name="مرفق")),
                ("attachment_name", models.CharField(blank=True, max_length=255, verbose_name="اسم المرفق")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="تاريخ الإرسال")),
                ("read_at", models.DateTimeField(blank=True, null=True, verbose_name="تاريخ القراءة")),
                ("sender_deleted", models.BooleanField(default=False)),
                ("recipient_deleted", models.BooleanField(default=False)),
                ("recipient", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="received_messages", to=settings.AUTH_USER_MODEL, verbose_name="المستلم")),
                ("reply_to", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to="dashboard.message", verbose_name="ردًا على")),
                ("sender", models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="sent_messages", to=settings.AUTH_USER_MODEL, verbose_name="المرسل")),
            ],
            options={
                "verbose_name": "رسالة",
                "verbose_name_plural": "البريد الداخلي",
                "ordering": ["-created_at", "-id"],
            },
        ),
    ]
