@echo off
chcp 65001 >nul
title نظام الفحص والتدقيق - التشغيل التجريبي
cd /d "%~dp0"

echo ==================================================
echo   نظام الفحص والتدقيق التربوي - التشغيل التجريبي
echo ==================================================

set SITE_MODE=public
call ".venv\Scripts\activate.bat"
rem المسار الصحيح للبيئة حتى لو نُقل مجلد النظام
set "VIRTUAL_ENV=%~dp0.venv"
set "PATH=%~dp0.venv\Scripts;%PATH%"

rem منفذ فارغ في كل تشغيل، حتى لا يتعارض مع أي خادم آخر يعمل على الجهاز
set "PORT="
for /f "usebackq" %%p in (`python -c "import socket;s=socket.socket();s.bind(('127.0.0.1',0));print(s.getsockname()[1])"`) do set "PORT=%%p"
if not defined PORT set "PORT=8642"

rem خادم التشغيل (أسرع وأثبت من خادم التطوير)
python -m pip show waitress >nul 2>&1 || (
    echo تثبيت خادم التشغيل waitress لأول مرة...
    python -m pip install waitress
)

rem برنامج النفق الآمن (Cloudflare)
where cloudflared >nul 2>&1 || (
    echo.
    echo لم أجد برنامج cloudflared. ثبّته مرة واحدة بالأمر:
    echo     winget install --id Cloudflare.cloudflared
    echo ثم أغلق هذه النافذة وشغّل الملف مرة أخرى.
    pause
    exit /b 1
)

echo تجهيز ملفات التنسيق...
python manage.py collectstatic --noinput >nul

echo نسخة احتياطية قبل التشغيل...
python manage.py backup_data

echo تحديث قاعدة البيانات إن لزم...
python manage.py migrate --noinput

echo.
echo فتح النفق الآمن في نافذة مستقلة...
echo انسخ الرابط الذي ينتهي بـ  trycloudflare.com  من تلك النافذة وشاركه مع الأعضاء.
start "رابط الموقع - Cloudflare" cmd /k cloudflared tunnel --url http://127.0.0.1:%PORT%

echo.
echo الموقع يعمل الآن. لا تغلق هذه النافذة طوال فترة الاستخدام.
python -m waitress --listen=127.0.0.1:%PORT% --threads=12 config.wsgi:application

echo.
echo توقف الخادم. إن ظهر خطأ أعلاه فأرسل صورة هذه النافذة.
pause
