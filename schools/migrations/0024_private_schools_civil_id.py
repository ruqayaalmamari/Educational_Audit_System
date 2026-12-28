from django.db import migrations


def forwards(apps, schema_editor):
    """المدارس الخاصة (الفريقان الثالث والرابع): رقم المعلم هو الرقم المدني."""
    TeacherRoster = apps.get_model("schools", "TeacherRoster")
    TeacherRoster.objects.filter(school__team__in=[3, 4]).update(id_kind="civil")


class Migration(migrations.Migration):

    dependencies = [
        ("schools", "0023_booking_change"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
