from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("forms_library", "0022_additional_forms"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="physicsaudit",
            name="approved_at",
            field=models.DateTimeField(blank=True, null=True, verbose_name="تاريخ اعتماد رئيس الفريق"),
        ),
        migrations.AddField(
            model_name="physicsaudit",
            name="approved_by",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="approved_audits", to=settings.AUTH_USER_MODEL, verbose_name="اعتمدها"),
        ),
    ]
