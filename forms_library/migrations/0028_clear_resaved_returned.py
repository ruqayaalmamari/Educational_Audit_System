from datetime import timedelta

from django.db import migrations
from django.db.models import F


def clear(apps, schema_editor):
    """الاستمارات المُرجعة التي عدّلها الفاحص وحفظها بعد إرجاعها: تُعد مُعاد إرسالها."""
    PhysicsAudit = apps.get_model("forms_library", "PhysicsAudit")
    for a in PhysicsAudit.objects.filter(returned_at__isnull=False, updated_at__gt=F("returned_at") + timedelta(minutes=1)):
        PhysicsAudit.objects.filter(pk=a.pk).update(returned_at=None, resubmitted_at=a.updated_at)


class Migration(migrations.Migration):

    dependencies = [
        ("forms_library", "0027_blankform_results_category"),
    ]

    operations = [
        migrations.RunPython(clear, migrations.RunPython.noop),
    ]
