#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""
import os
import sys
from pathlib import Path


def use_project_venv():
    """
    تشغيل المشروع دائمًا ببيئة .venv الخاصة به
    (التي تحتوي على python-docx و pywin32)،
    حتى لو كُتب الأمر: python manage.py runserver
    """
    base_dir = Path(__file__).resolve().parent
    venv_dir = base_dir / ".venv"
    venv_python = venv_dir / "Scripts" / "python.exe"

    if not venv_python.is_file():
        return

    try:
        already_in_venv = (
            Path(sys.prefix).resolve() == venv_dir.resolve()
        )
    except OSError:
        already_in_venv = False

    if already_in_venv:
        return

    import subprocess

    try:
        code = subprocess.call(
            [str(venv_python), str(Path(__file__).resolve()),
             *sys.argv[1:]]
        )
    except KeyboardInterrupt:
        code = 0

    sys.exit(code)


def main():
    """Run administrative tasks."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == '__main__':
    use_project_venv()
    main()
