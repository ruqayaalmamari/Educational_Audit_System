from django.db import migrations


def approve_form_rows(apps, schema_editor):
    """المعلمون المضافون من الاستمارات يُعتمدون تلقائيًا (ويمكن للمقرر أو الرئيس حذفهم)."""
    TeacherRoster = apps.get_model("schools", "TeacherRoster")
    TeacherRoster.objects.filter(source="form", pending_review=True, diff_kind="").update(pending_review=False)


class Migration(migrations.Migration):

    dependencies = [
        ("schools", "0011_roster_reserve"),
    ]

    operations = [
        migrations.RunPython(approve_form_rows, migrations.RunPython.noop),
    ]
