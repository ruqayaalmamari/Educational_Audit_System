from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("dashboard", "0005_finalreport_signatures"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ForumPost",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("channel", models.CharField(choices=[("general", "عام"), ("team", "الفريق")], db_index=True, default="general", max_length=10, verbose_name="القناة")),
                ("team", models.IntegerField(blank=True, db_index=True, null=True, verbose_name="الفريق")),
                ("kind", models.CharField(choices=[("alert", "تنبيه"), ("circular", "تعميم"), ("question", "استفسار"), ("note", "ملاحظة")], default="note", max_length=10, verbose_name="النوع")),
                ("title", models.CharField(blank=True, max_length=200, verbose_name="العنوان")),
                ("body", models.TextField(verbose_name="النص")),
                ("author_name", models.CharField(blank=True, max_length=255, verbose_name="اسم الكاتب")),
                ("author_role", models.CharField(blank=True, max_length=255, verbose_name="وظيفة الكاتب")),
                ("pinned", models.BooleanField(default=False, verbose_name="مثبت")),
                ("attachment", models.FileField(blank=True, upload_to="forum/%Y/%m/", verbose_name="مرفق")),
                ("attachment_name", models.CharField(blank=True, max_length=255, verbose_name="اسم المرفق")),
                ("emailed", models.BooleanField(default=False, verbose_name="أُرسل بالبريد")),
                ("edited", models.BooleanField(default=False, verbose_name="عُدّل")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="تاريخ النشر")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="آخر تعديل")),
                ("last_activity", models.DateTimeField(blank=True, db_index=True, null=True, verbose_name="آخر نشاط")),
                ("author", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="forum_posts", to=settings.AUTH_USER_MODEL, verbose_name="الكاتب")),
                ("parent", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name="replies", to="dashboard.forumpost", verbose_name="رد على")),
            ],
            options={
                "verbose_name": "منشور",
                "verbose_name_plural": "لوحة النقاش",
                "ordering": ["-pinned", "-last_activity", "-id"],
            },
        ),
        migrations.CreateModel(
            name="ForumRead",
            fields=[
                ("id", models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("read_at", models.DateTimeField(verbose_name="آخر قراءة")),
                ("acknowledged_at", models.DateTimeField(blank=True, null=True, verbose_name="تم الاطلاع")),
                ("post", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="reads", to="dashboard.forumpost")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "قراءة منشور",
                "verbose_name_plural": "قراءات المنشورات",
                "constraints": [models.UniqueConstraint(fields=("user", "post"), name="unique_forum_read")],
            },
        ),
    ]
