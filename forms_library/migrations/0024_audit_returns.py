from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("forms_library", "0023_physicsaudit_approval"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="physicsaudit",
            name="returned_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="تاريخ الإرجاع للفاحص"),
        ),
        migrations.AddField(
            model_name="physicsaudit",
            name="returned_by",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="returned_audits", to=settings.AUTH_USER_MODEL, verbose_name="أرجعها"),
        ),
        migrations.AddField(
            model_name="physicsaudit",
            name="return_note",
            field=models.TextField(blank=True, verbose_name="ملاحظة الإرجاع"),
        ),
        migrations.AddField(
            model_name="physicsaudit",
            name="resubmitted_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="تاريخ إعادة الإرسال"),
        ),
        migrations.CreateModel(
            name="AuditReview",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("action", models.CharField(choices=[("returned", "أُرجعت للفاحص"), ("resubmitted", "أُعيد إرسالها بعد التعديل"), ("approved", "اعتُمدت"), ("unapproved", "أُلغي اعتمادها")], max_length=20, verbose_name="الإجراء")),
                ("note", models.TextField(blank=True, verbose_name="الملاحظة")),
                ("user_name", models.CharField(blank=True, max_length=255, verbose_name="الاسم")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="التاريخ")),
                ("audit", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="reviews", to="forms_library.physicsaudit", verbose_name="الاستمارة")),
                ("user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL, verbose_name="المستخدم")),
            ],
            options={
                "verbose_name": "مراجعة استمارة",
                "verbose_name_plural": "سجل مراجعة الاستمارات",
                "ordering": ["created_at", "id"],
            },
        ),
    ]
