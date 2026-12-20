# دور "مشرف عام" وإتاحة ترك الفريق فارغًا له

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("members", "0003_memberaccess_credentials_delivered_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="teammember",
            name="team",
            field=models.IntegerField(blank=True, choices=[(1, "الفريق الأول"), (2, "الفريق الثاني"), (3, "الفريق الثالث"), (4, "الفريق الرابع")], null=True, verbose_name="الفريق"),
        ),
        migrations.AlterField(
            model_name="teammember",
            name="role",
            field=models.CharField(choices=[("leader", "رئيس الفريق"), ("secretary", "المقرر"), ("examiner", "فاحص"), ("supervisor", "مشرف عام")], default="examiner", max_length=20, verbose_name="الدور في الفريق"),
        ),
    ]
