from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("dashboard", "0003_activitylog_deletedrecord"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="MemberSignature",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("image", models.BinaryField(verbose_name="صورة التوقيع")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="آخر تحديث")),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="signature", to=settings.AUTH_USER_MODEL, verbose_name="المستخدم")),
            ],
            options={
                "verbose_name": "توقيع عضو",
                "verbose_name_plural": "تواقيع الأعضاء",
            },
        ),
    ]
