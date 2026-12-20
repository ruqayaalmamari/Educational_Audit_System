"""
تحديث قوائم الفرق من ملف Excel (كشف بيانات أعضاء لجان الفحص والتدقيق).

    python manage.py apply_team_lists "ملف.xlsx"            ← معاينة فقط (لا يغيّر شيئًا)
    python manage.py apply_team_lists "ملف.xlsx" --apply    ← تنفيذ التغييرات

- الأوراق الأربع الأولى = الفرق 1 إلى 4 بالترتيب.
- المطابقة برقم الملف، ثم بالاسم إذا تغيّر رقم الملف (تصحيح رقم).
- الأعضاء غير الموجودين في الملف: يُحذفون مع استماراتهم (تذهب لسلة المحذوفات)،
  ما لم يُستعمل الخيار --keep-missing.
- الأعضاء الجدد: يُنشأ لهم حساب (اسم المستخدم = رقم الملف) بكلمة المرور الافتراضية.
"""

import re

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from members.models import MemberAccess, TeamMember

ROLE = {"رئيس اللجنة": "leader", "مقرر": "secretary", "عضو": "examiner", "مشرف عام": "supervisor"}


def norm_fn(value):
    if value is None:
        return ""
    s = re.sub(r"\.0$", "", str(value).strip())
    return re.sub(r"\s+", "", s)


def clean(value):
    return re.sub(r"\s+", " ", str(value or "").replace("\xa0", " ")).strip()


def name_key(name):
    s = clean(name)
    s = re.sub(r"\b(بن|بنت)\b", " ", s)
    s = s.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ّ": ""}))
    s = re.sub(r"(ية|يه)$", "ي", s.strip())
    words = [w for w in s.split() if w]
    return (words[0], words[-1][:-1] if len(words[-1]) > 3 else words[-1]) if words else ("", "")


def read_rows(path):
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True)
    if len(wb.worksheets) < 4:
        raise CommandError("الملف يجب أن يحتوي أربع أوراق (للفرق الأربعة).")
    rows, seen = [], set()
    for team, ws in enumerate(wb.worksheets[:4], start=1):
        order = 0
        for r in ws.iter_rows(min_row=3, values_only=True):
            r = list(r) + [None] * 9
            name = clean(r[2])
            if not name:
                continue
            role = ROLE.get(clean(r[8]))
            if role is None:
                raise CommandError(f"مهمة غير معروفة «{r[8]}» للعضو {name} (الفريق {team}).")
            fn = norm_fn(r[3])
            if not fn:
                raise CommandError(f"رقم الملف فارغ للعضو {name} (الفريق {team}).")
            if fn in seen:
                continue  # المشرف العام مكرر في كل ورقة
            seen.add(fn)
            order += 1
            subject = clean(r[5]).replace("ـ", "").strip()
            rows.append({
                "team": None if role == "supervisor" else team,
                "order": 0 if role == "supervisor" else order,
                "name": name,
                "file": fn,
                "phone": norm_fn(r[4]),
                "spec": subject or clean(r[6]),
                "email": clean(r[7]),
                "role": role,
            })
    return rows


class Command(BaseCommand):
    help = "تحديث قوائم الفرق من ملف Excel"

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--apply", action="store_true", help="تنفيذ التغييرات (بدونها معاينة فقط)")
        parser.add_argument("--keep-missing", action="store_true", help="عدم حذف الأعضاء غير الموجودين في الملف")

    def handle(self, path, apply=False, keep_missing=False, **opts):
        from dashboard.system_admin import _default_password
        from forms_library.models import PhysicsAudit

        User = get_user_model()
        if str(path).lower().endswith(".json"):
            import json
            with open(path, encoding="utf-8") as fh:
                rows = json.load(fh)
        else:
            try:
                rows = read_rows(path)
            except ModuleNotFoundError:
                raise CommandError("مكتبة openpyxl غير مثبتة؛ استخدم ملف team_lists_2026.json بدل ملف Excel.")
        members = list(TeamMember.objects.all())
        by_fn = {norm_fn(m.file_number): m for m in members}

        plan, matched = [], set()
        for row in rows:
            member = by_fn.get(row["file"])
            how = "رقم الملف"
            if member is None:
                key = name_key(row["name"])
                cands = [m for m in members if m.pk not in matched and norm_fn(m.file_number) not in {r["file"] for r in rows}
                         and name_key(m.name) == key]
                if len(cands) == 1:
                    member, how = cands[0], "الاسم (تصحيح رقم الملف)"
            if member is not None:
                matched.add(member.pk)
            plan.append((row, member, how))

        missing = [m for m in members if m.pk not in matched]
        out = self.stdout.write
        out(f"أعضاء الملف: {len(rows)}  |  الحاليون: {len(members)}")
        for t in (1, 2, 3, 4):
            out(f"  الفريق {t}: {sum(1 for r in rows if r['team'] == t)} عضوًا")
        new = [p for p in plan if p[1] is None]
        moved = [p for p in plan if p[1] is not None and (p[1].team != p[0]["team"] or p[1].role != p[0]["role"])]
        fixed = [p for p in plan if p[1] is not None and p[2] != "رقم الملف"]
        out(f"\nجدد: {len(new)}")
        for r, _m, _h in new:
            out(f"  + {r['name']} ({r['file']}) – الفريق {r['team']} – {r['role']}")
        out(f"\nتغيّر الفريق أو الدور: {len(moved)}")
        for r, m, _h in moved:
            out(f"  ~ {r['name']}: {m.team}/{m.role} ← {r['team']}/{r['role']}")
        out(f"\nتصحيح رقم الملف: {len(fixed)}")
        for r, m, _h in fixed:
            out(f"  # {r['name']}: {m.file_number} ← {r['file']}")
        out(f"\nغير موجودين في الملف: {len(missing)}{' (سيبقون)' if keep_missing else ' (سيُحذفون مع استماراتهم)'}")
        for m in missing:
            acc = MemberAccess.objects.filter(member=m).first()
            n = PhysicsAudit.objects.filter(examiner_id=acc.user_id).count() if acc else 0
            out(f"  - {m.name} ({m.file_number}) – الفريق {m.team} – استمارات: {n}")

        if not apply:
            out("\nمعاينة فقط. للتنفيذ أضف --apply")
            return

        created_accounts = 0
        with transaction.atomic():
            for row, member, _how in plan:
                if member is None:
                    member = TeamMember()
                member.name = row["name"]
                member.file_number = row["file"]
                member.phone = row["phone"]
                member.specialization = row["spec"]
                member.team = row["team"]
                member.role = row["role"]
                member.list_order = row["order"]
                member.save()

                access = MemberAccess.objects.select_related("user").filter(member=member).first()
                if access is None:
                    if User.objects.filter(username=row["file"]).exists():
                        user = User.objects.get(username=row["file"])
                        if hasattr(user, "memberaccess"):
                            raise CommandError(f"اسم المستخدم {row['file']} مرتبط بعضو آخر.")
                    else:
                        user = User.objects.create_user(
                            username=row["file"], password=_default_password(),
                            email=row["email"], is_active=True,
                        )
                        created_accounts += 1
                    MemberAccess.objects.create(user=user, member=member,
                                                must_change_password=True, credentials_delivered=True)
                else:
                    user = access.user
                    changed = []
                    if row["email"] and user.email != row["email"]:
                        user.email = row["email"]; changed.append("email")
                    if not user.is_superuser and user.username != row["file"] and \
                            not User.objects.filter(username=row["file"]).exclude(pk=user.pk).exists():
                        user.username = row["file"]; changed.append("username")
                    if changed:
                        user.save(update_fields=changed)

            if not keep_missing:
                for m in missing:
                    access = MemberAccess.objects.select_related("user").filter(member=m).first()
                    if access:
                        user = access.user
                        if user.is_superuser:
                            continue
                        for audit in PhysicsAudit.objects.filter(examiner=user):
                            audit.delete()
                        access.delete()
                        m.delete()
                        user.delete()
                    else:
                        m.delete()

        out(self.style.SUCCESS(
            f"\nتم التحديث: {len(plan)} عضوًا، حسابات جديدة: {created_accounts}، "
            f"محذوفون: {0 if keep_missing else len(missing)}."
        ))
