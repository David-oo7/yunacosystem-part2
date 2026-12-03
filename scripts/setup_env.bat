@echo off
REM ============================================================
REM Yuna - muhitni sozlash/qayta tiklash.
REM Python topish+yuklab olish, pip paketlar, .env yaratish,
REM kerak bo'lsa reja vazifalari (avtostart) va ishga tushirish.
REM
REM Ishlatish:
REM   setup_env.bat                 - faqat Python + paketlar + .env
REM   setup_env.bat -Autostart      - reja vazifalarini ham qo'shadi
REM   setup_env.bat -Autostart -Keys - kalitlar oynasini ham ochadi
REM   setup_env.bat -Launch         - bot + kampanionni ishga tushiradi
REM ============================================================
cd /d "%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_env.ps1" %*
echo.
echo Batafsil yozuv: memory\install_log.txt
pause
