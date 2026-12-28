@echo off
chcp 65001 >nul
title نظام الفحص والتدقيق - تشغيل محلي
cd /d "%~dp0"

echo ==================================================
echo   نظام الفحص والتدقيق التربوي - تشغيل محلي (بدون Cloudflare)
echo ==================================================

set "SITE_MODE="
call ".venv\Scripts\activate.bat"
set "VIRTUAL_ENV=%~dp0.venv"
set "PATH=%~dp0.venv\Scripts;%PATH%"

echo نسخة احتياطية قبل التشغيل...
python manage.py backup_data

echo تحديث قاعدة البيانات إن لزم...
python manage.py migrate --noinput

echo.
echo الموقع يعمل على هذا الجهاز فقط:  http://127.0.0.1:8000/
echo لا تغلق هذه النافذة طوال فترة الاستخدام.
start "" http://127.0.0.1:8000/
python manage.py runserver 127.0.0.1:8000

echo.
echo توقف الخادم. إن ظهر خطأ أعلاه فأرسل صورة هذه النافذة.
pause
