"""أسماء شعب كل معلم من كشوف المدارس (الاستمارات المجمّعة – عمود «الشعبة»)."""

import json
import re
from pathlib import Path

from django.conf import settings
from django.db import migrations, models


def _norm(text):
    text = (text or "").strip()
    text = re.sub("[ً-ْـ]", "", text)
    text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"\s+", " ", text)


def _file(v):
    v = str(v or "").strip()
    if v.endswith(".0"):
        v = v[:-2]
    return v.lstrip("0")


def load_sections(apps, schema_editor):
    path = Path(settings.BASE_DIR) / "data" / "teacher_sections_2026.json"
    if not path.is_file():
        path = Path(settings.BASE_DIR) / "teacher_sections_2026.json"
    if not path.is_file():
        return
    rows = json.loads(path.read_text(encoding="utf-8")).get("rows") or []
    T = apps.get_model("schools", "TeacherRoster")
    idx = {}
    for r in T.objects.select_related("school").all():
        idx.setdefault((str(r.school.code).strip(), _file(r.file_number)), []).append(r)
    try:
        from schools.roster import family_for_subject
    except Exception:  # noqa: BLE001
        family_for_subject = None
    changed = []
    for x in rows:
        lst = idx.get((str(x.get("code") or "").strip(), _file(x.get("file"))), [])
        if not lst:
            continue
        m = [r for r in lst if _norm(r.subject) == _norm(x.get("subject"))]
        if not m and family_for_subject:
            fam = family_for_subject(x.get("subject") or "")
            m = [r for r in lst if fam and r.family == fam]
        if not m and len(lst) == 1:
            m = lst
        for r in m[:1]:
            if not r.section_names:
                r.section_names = (x.get("sections") or "")[:200]
                changed.append(r)
    T.objects.bulk_update(changed, ["section_names"], batch_size=500)


class Migration(migrations.Migration):
    dependencies = [("schools", "0019_school_stamp")]

    operations = [
        migrations.AddField(
            model_name="teacherroster",
            name="section_names",
            field=models.CharField(blank=True, max_length=200, verbose_name="أسماء الشعب"),
        ),
        migrations.RunPython(load_sections, migrations.RunPython.noop),
    ]
