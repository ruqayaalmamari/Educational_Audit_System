@echo off
chcp 65001 >nul
title إصلاح بيئة بايثون للنظام
cd /d "%~dp0"

set "BASE=C:\Users\DELL\AppData\Local\Python\pythoncore-3.15-64\python.exe"
if not exist "%BASE%" (
    echo لم أجد بايثون في المسار المعتاد، أبحث عن مشغّل py...
    set "BASE=py -3"
)

echo إعادة تجهيز بيئة النظام (.venv) في مكانها الحالي...
%BASE% -m venv --upgrade "%~dp0.venv"
if errorlevel 1 goto :err

echo.
echo التحقق...
"%~dp0.venv\Scripts\python.exe" -c "import django, waitress, docx; print('بيئة النظام سليمة. Django', django.get_version())"
if errorlevel 1 goto :err

echo.
echo تم الإصلاح. شغّل الآن start_public.bat
pause
exit /b 0

:err
echo.
echo لم يكتمل الإصلاح. أرسل صورة هذه النافذة.
pause
exit /b 1
