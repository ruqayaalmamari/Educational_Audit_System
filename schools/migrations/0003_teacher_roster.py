from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("schools", "0002_visit_plan"),
    ]

    operations = [
        migrations.CreateModel(
            name="TeacherRoster",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("team", models.IntegerField(choices=[(1, "الفريق الأول"), (2, "الفريق الثاني"), (3, "الفريق الثالث"), (4, "الفريق الرابع")], db_index=True, verbose_name="الفريق")),
                ("file_number", models.CharField(db_index=True, max_length=30, verbose_name="الرقم الوظيفي")),
                ("name", models.CharField(max_length=200, verbose_name="اسم المعلم")),
                ("subject", models.CharField(max_length=100, verbose_name="المادة (كما في الكشف)")),
                ("family", models.CharField(blank=True, db_index=True, max_length=40, verbose_name="مادة الاستمارة")),
                ("sections", models.PositiveSmallIntegerField(default=0, verbose_name="عدد الشعب")),
                ("source", models.CharField(choices=[("db", "قاعدة البيانات"), ("school", "كشف المدرسة"), ("manual", "إضافة يدوية")], default="db", max_length=10, verbose_name="المصدر")),
                ("excluded", models.BooleanField(default=False, verbose_name="غير خاضع للفحص")),
                ("exclude_reason", models.CharField(blank=True, max_length=200, verbose_name="سبب الاستبعاد")),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("school", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="roster", to="schools.school", verbose_name="المدرسة")),
            ],
            options={
                "verbose_name": "معلم خاضع للفحص",
                "verbose_name_plural": "قوائم المعلمين",
                "ordering": ["school", "subject", "name"],
                "constraints": [models.UniqueConstraint(fields=("school", "file_number", "subject"), name="uniq_roster_school_teacher_subject")],
            },
        ),
    ]
