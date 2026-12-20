
import secrets
import string

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import connection, transaction

from members.models import TeamMember, MemberAccess


def generate_password():
    alphabet = string.ascii_letters + string.digits + "!@#$%*-_"
    while True:
        password = "".join(
            secrets.choice(alphabet) for _ in range(20)
        )
        if (
            any(c.islower() for c in password)
            and any(c.isupper() for c in password)
            and any(c.isdigit() for c in password)
            and any(c in "!@#$%*-_" for c in password)
        ):
            return password


class Command(BaseCommand):
    help = "فحص أو إنشاء حسابات أعضاء الفريقين الأول والثاني"

    def add_arguments(self, parser):
        parser.add_argument(
            "--create",
            action="store_true",
            help="تنفيذ إنشاء الحسابات بعد مراجعة الفحص",
        
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="تحديد عدد الحسابات التي سيتم إنشاؤها",
        )
    def handle(self, *args, **options):
        from django.db import connection
        self.stdout.write(f"قاعدة البيانات المستخدمة: {connection.settings_dict['NAME']}")
        User = get_user_model()

        members = TeamMember.objects.filter(
            team__in=[1, 2]
        ).order_by("team", "list_order")

        ready = []
        missing = 0
        linked = 0
        existing = 0

        for member in members:
            username = str(member.file_number or "").strip()

            if not username:
                missing += 1
                continue

            if MemberAccess.objects.filter(member=member).exists():
                linked += 1
                continue

            if User.objects.filter(username=username).exists():
                existing += 1
                continue

            ready.append((member, username))

        self.stdout.write("\n=== تقرير الحسابات ===")
        self.stdout.write(f"إجمالي الأعضاء: {members.count()}")
        self.stdout.write(f"جاهزون: {len(ready)}")
        self.stdout.write(f"بدون رقم ملف: {missing}")
        self.stdout.write(f"مرتبطون مسبقًا: {linked}")
        self.stdout.write(f"أسماء مستخدمين موجودة: {existing}")

        if not options["create"]:
            self.stdout.write(
                self.style.SUCCESS(
                    "\nوضع الفحص فقط: لم يتم إنشاء أي حساب."
                )
            )
            return


        if existing:
            self.stderr.write(
                self.style.ERROR(
                    "توقف الإنشاء: توجد أسماء مستخدمين متعارضة."
                )
            )
            return

        if missing:
            self.stdout.write(
                self.style.WARNING(
                    f"تنبيه: سيتم استثناء {missing} عضو دون رقم ملف وظيفي."
                )
            )

        if not ready:
            self.stdout.write("لا توجد حسابات جديدة.")
            return
        if options["limit"] is not None:
            if options["limit"] < 1:
                self.stderr.write("يجب أن يكون العدد أكبر من صفر.")
                return

            ready = ready[:options["limit"]]
        self.stdout.write(
            self.style.WARNING(
                "\nسيتم إنشاء الحسابات دون طباعة كلمات المرور."
            )
        )

        created = 0

        with transaction.atomic():
            for member, username in ready:
                user = User.objects.create_user(
                    username=username,
                    password=generate_password(),
                    is_staff=False,
                    is_superuser=False,
                    is_active=False,
                )

                MemberAccess.objects.create(
                    user=user,
                    member=member,
                    must_change_password=True,
                )

                created += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"\nتم إنشاء {created} حسابًا غير مفعّل."
            )
        )
        self.stdout.write(
            "الحسابات غير قابلة للدخول حتى إعداد آلية آمنة "
            "لتسليم كلمات المرور وتفعيلها."
        )
