"""
نسخة احتياطية كاملة إلى OneDrive:
    python manage.py backup_data

- قاعدة البيانات (نسخة آمنة حتى أثناء عمل الموقع).
- الملفات المرفوعة (MEDIA_ROOT): الاستمارات الفارغة وملفات PDF.
- القوالب والإعدادات الخاصة بالموقع (email_settings.json، secret_key.txt).
تُحفظ في ملف مضغوط مؤرخ، ويُبقى آخر BACKUP_KEEP نسخة.
"""

import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "نسخة احتياطية لقاعدة البيانات والملفات إلى OneDrive"

    def add_arguments(self, parser):
        parser.add_argument("--dest", help="مجلد آخر للحفظ بدل OneDrive")

    def handle(self, *args, **options):
        base = Path(settings.BASE_DIR)
        dest = Path(options["dest"] or getattr(settings, "BACKUP_DIR", base / "backups"))
        if not dest.parent.exists():
            dest = base / "backups"
            self.stdout.write(self.style.WARNING(
                f"لم أجد مجلد OneDrive، سأحفظ النسخة في: {dest}"
            ))
        dest.mkdir(parents=True, exist_ok=True)

        stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
        target = dest / f"audit_backup_{stamp}.zip"

        db_path = Path(settings.DATABASES["default"]["NAME"])
        media_root = Path(settings.MEDIA_ROOT)

        with tempfile.TemporaryDirectory() as folder:
            # نسخة متسقة من قاعدة البيانات عبر واجهة النسخ في SQLite
            snapshot = Path(folder) / "db.sqlite3"
            source = sqlite3.connect(str(db_path))
            copy = sqlite3.connect(str(snapshot))
            with copy:
                source.backup(copy)
            copy.close()
            source.close()

            files = 0
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.write(snapshot, "db.sqlite3")
                files += 1

                if media_root.exists():
                    for path in media_root.rglob("*"):
                        if path.is_file():
                            archive.write(path, Path("media") / path.relative_to(media_root))
                            files += 1

                for name in ("email_settings.json", "secret_key.txt", "default_password.txt"):
                    extra = base / name
                    if extra.exists():
                        archive.write(extra, f"settings/{name}")
                        files += 1

        keep = int(getattr(settings, "BACKUP_KEEP", 30))
        backups = sorted(dest.glob("audit_backup_*.zip"))
        for old in backups[:-keep]:
            old.unlink(missing_ok=True)

        size = target.stat().st_size / (1024 * 1024)
        self.stdout.write(self.style.SUCCESS(
            f"تم حفظ النسخة الاحتياطية ({files} ملف، {size:.1f} ميجابايت):\n{target}"
        ))
