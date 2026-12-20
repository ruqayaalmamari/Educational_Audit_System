@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem تسجيل نسخة احتياطية يومية تلقائية الساعة 2:00 ظهرًا (تُشغَّل مرة واحدة فقط)
schtasks /create /f /tn "Educational Audit Backup" /sc daily /st 14:00 /tr "\"%~dp0backup_now.bat\""
echo.
echo تم: ستُحفظ نسخة احتياطية يوميًا الساعة 2:00 ظهرًا في OneDrive (مجلد Educational_Audit_Backups).
pause
