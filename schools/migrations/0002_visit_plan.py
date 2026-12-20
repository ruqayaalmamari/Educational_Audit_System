from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("schools", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="school",
            name="wilayat",
            field=models.CharField(blank=True, max_length=60, verbose_name="الولاية"),
        ),
        migrations.AddField(
            model_name="school",
            name="school_type",
            field=models.CharField(blank=True, max_length=20, verbose_name="نوع المدرسة"),
        ),
        migrations.CreateModel(
            name="SchoolVisit",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("team", models.IntegerField(choices=[(1, "الفريق الأول"), (2, "الفريق الثاني"), (3, "الفريق الثالث"), (4, "الفريق الرابع")], verbose_name="الفريق")),
                ("visit_date", models.DateField(verbose_name="تاريخ الزيارة")),
                ("location", models.CharField(blank=True, max_length=200, verbose_name="مكان الفحص")),
                ("order", models.PositiveIntegerField(default=0, verbose_name="الترتيب")),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("school", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="visit_plan", to="schools.school", verbose_name="المدرسة")),
            ],
            options={
                "verbose_name": "زيارة مخططة",
                "verbose_name_plural": "خطة الزيارات",
                "ordering": ["team", "visit_date", "order"],
            },
        ),
    ]
