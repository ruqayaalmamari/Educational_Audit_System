"""
توحيد كلمة المرور الأولية لحسابات الأعضاء وتفعيلها عند أول دخول.

    python manage.py reset_member_passwords            (جميع الأعضاء)
    python manage.py reset_member_passwords --only-new (من لم يفعّل حسابه بعد)

- تُضبط كلمة المرور إلى القيمة في ملف default_password.txt (أو --password).
- يُطلب من العضو عند الدخول الأول تغييرها، وبذلك يتفعل حسابه.
- يُحدَّث البريد الإلكتروني من ملف الفرق لاستعادة كلمة المرور.
"""

import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from members.accounts import DEFAULT_MEMBER_PASSWORD
from members.models import MemberAccess

DATA_FILE = Path(__file__).resolve().parents[2] / "data" / "teams_2026.json"


class Command(BaseCommand):
    help = "توحيد كلمة المرور الأولية لحسابات الأعضاء"

    def add_arguments(self, parser):
        parser.add_argument("--password", default=DEFAULT_MEMBER_PASSWORD)
        parser.add_argument(
            "--only-new",
            action="store_true",
            help="الحسابات التي لم تُفعّل بعد فقط",
        )

    def handle(self, *args, **options):
        emails = {}
        if DATA_FILE.exists():
            data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            for record in data.get("members", []):
                number = str(record.get("file_number") or "").strip()
                email = (record.get("email") or "").strip()
                if number and email:
                    emails[number] = email

        accesses = MemberAccess.objects.select_related("user").filter(
            user__is_superuser=False
        )
        if options["only_new"]:
            accesses = accesses.filter(must_change_password=True)

        count = 0
        with transaction.atomic():
            for access in accesses:
                user = access.user
                user.set_password(options["password"])
                user.is_active = True
                if emails.get(user.username):
                    user.email = emails[user.username]
                user.save()

                access.must_change_password = True
                access.credentials_delivered = True
                access.save()
                count += 1

        self.stdout.write(self.style.SUCCESS(
            f"تم ضبط كلمة المرور الأولية لـ {count} حساب، "
            "وسيُطلب من كل عضو تفعيل حسابه عند أول دخول."
        ))
