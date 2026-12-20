"""
استيراد أعضاء الفرق الأربعة من ملف البيانات (JSON).

الاستخدام:
    python manage.py import_team_members              (فحص فقط، لا يغيّر شيئًا)
    python manage.py import_team_members --apply      (تنفيذ الاستيراد)

ما يفعله عند التنفيذ:
- يطابق الأعضاء الموجودين برقم الملف، ويحدّث فريقهم ودورهم وبياناتهم
  (حساباتهم تبقى كما هي).
- يضيف الأعضاء الجدد، وينشئ لكل منهم حسابًا غير مفعّل
  (اسم المستخدم = رقم الملف)، ويُفعَّل لاحقًا من صفحة إدارة الحسابات.
- يحذف الأعضاء غير الموجودين في الملف مع حساباتهم غير المفعّلة.
  الحساب المفعّل أو الذي له استمارات محفوظة لا يُحذف أبدًا.
"""

import json
import secrets
import string
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from members.accounts import DEFAULT_MEMBER_PASSWORD
from members.models import MemberAccess, TeamMember


DEFAULT_FILE = (
    Path(__file__).resolve().parents[2] / "data" / "teams_2026.json"
)


def generate_password():
    alphabet = string.ascii_letters + string.digits + "!@#$%*-_"
    while True:
        password = "".join(secrets.choice(alphabet) for _ in range(20))
        if (
            any(c.islower() for c in password)
            and any(c.isupper() for c in password)
            and any(c.isdigit() for c in password)
            and any(c in "!@#$%*-_" for c in password)
        ):
            return password


class Command(BaseCommand):
    help = "استيراد أعضاء الفرق الأربعة من ملف البيانات"

    def add_arguments(self, parser):
        parser.add_argument(
            "file",
            nargs="?",
            default=str(DEFAULT_FILE),
            help="مسار ملف البيانات (JSON)",
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            help="تنفيذ الاستيراد (بدونه فحص فقط)",
        )

    def handle(self, *args, **options):
        path = Path(options["file"])
        if not path.is_file():
            raise CommandError(f"الملف غير موجود: {path}")

        data = json.loads(path.read_text(encoding="utf-8"))
        records = data["members"]

        User = get_user_model()

        file_numbers = [r["file_number"] for r in records if r["file_number"]]
        if len(file_numbers) != len(set(file_numbers)):
            raise CommandError("يوجد رقم ملف مكرر في ملف البيانات.")

        existing = {
            m.file_number: m
            for m in TeamMember.objects.exclude(file_number="")
        }

        to_update, to_create = [], []
        for record in records:
            member = existing.get(record["file_number"])
            if member is not None:
                to_update.append((member, record))
            else:
                to_create.append(record)

        keep_numbers = set(file_numbers)
        to_delete, to_keep = [], []

        for member in TeamMember.objects.all():
            if member.file_number and member.file_number in keep_numbers:
                continue

            access = MemberAccess.objects.filter(
                member=member
            ).select_related("user").first()

            if access is not None:
                user = access.user
                has_forms = user.physicsaudit_set.exists()
                if user.is_active or has_forms or user.is_staff:
                    to_keep.append(member)
                    continue

            to_delete.append(member)

        # تقرير
        self.stdout.write("\n=== تقرير الاستيراد ===")
        self.stdout.write(f"أعضاء في الملف: {len(records)}")
        self.stdout.write(f"موجودون (سيتم تحديثهم): {len(to_update)}")
        self.stdout.write(f"جدد (سيتم إضافتهم): {len(to_create)}")
        self.stdout.write(
            f"غير موجودين في الملف (سيتم حذفهم): {len(to_delete)}"
        )
        for member in to_delete:
            self.stdout.write(f"   - {member.name} ({member.file_number or 'بدون رقم'})")

        if to_keep:
            self.stdout.write(
                self.style.WARNING(
                    "لن يُحذفوا لأن حساباتهم مفعّلة أو لهم استمارات محفوظة:"
                )
            )
            for member in to_keep:
                self.stdout.write(f"   - {member.name} ({member.file_number})")

        if not options["apply"]:
            self.stdout.write(
                self.style.SUCCESS(
                    "\nوضع الفحص فقط: لم يتم تغيير أي شيء.\n"
                    "للتنفيذ: python manage.py import_team_members --apply"
                )
            )
            return

        fields = ("name", "phone", "specialization", "team", "role")

        with transaction.atomic():
            # 1) حذف الأعضاء غير الموجودين في الملف
            deleted = 0
            for member in to_delete:
                access = MemberAccess.objects.filter(member=member).first()
                if access is not None:
                    user = access.user
                    access.delete()
                    user.delete()
                member.delete()
                deleted += 1

            # 2) تحديث الأعضاء الموجودين
            for member, record in to_update:
                for field in fields:
                    setattr(member, field, record[field])
                member.list_order = record.get("list_order", 0)
                member.save()

            # 3) إضافة الأعضاء الجدد
            created_members = []
            for record in to_create:
                member = TeamMember.objects.create(
                    name=record["name"],
                    file_number=record["file_number"],
                    phone=record["phone"],
                    specialization=record["specialization"],
                    team=record["team"],
                    role=record["role"],
                    list_order=record.get("list_order", 0),
                )
                created_members.append(member)

            # 4) حسابات غير مفعّلة لمن ليس له حساب
            accounts = 0
            skipped = []
            for record in records:
                if not record["file_number"]:
                    continue

                member = TeamMember.objects.get(
                    file_number=record["file_number"]
                )
                if MemberAccess.objects.filter(member=member).exists():
                    continue

                username = record["file_number"]
                if User.objects.filter(username=username).exists():
                    skipped.append(member)
                    continue

                # كلمة مرور أولية موحدة، ويُفعَّل الحساب بتغييرها عند أول دخول
                user = User.objects.create_user(
                    username=username,
                    password=DEFAULT_MEMBER_PASSWORD,
                    email=(record.get("email") or "").strip(),
                    is_active=True,
                )
                MemberAccess.objects.create(
                    user=user,
                    member=member,
                    must_change_password=True,
                    credentials_delivered=True,
                )
                accounts += 1

        self.stdout.write(self.style.SUCCESS("\nتم الاستيراد بنجاح:"))
        self.stdout.write(f"   حذف: {deleted}")
        self.stdout.write(f"   تحديث: {len(to_update)}")
        self.stdout.write(f"   إضافة: {len(created_members)}")
        self.stdout.write(f"   حسابات جديدة (كلمة المرور الأولية الموحدة): {accounts}")
        if skipped:
            self.stdout.write(
                self.style.WARNING(
                    "لم يُنشأ حساب لهؤلاء لأن اسم المستخدم مستخدم مسبقًا:"
                )
            )
            for member in skipped:
                self.stdout.write(f"   - {member.name} ({member.file_number})")
