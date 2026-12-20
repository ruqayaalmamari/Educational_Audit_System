from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("dashboard", "0004_membersignature"),
    ]

    operations = [
        migrations.AddField(
            model_name="finalreport",
            name="signatures",
            field=models.JSONField(blank=True, default=dict, verbose_name="التواقيع"),
        ),
    ]
