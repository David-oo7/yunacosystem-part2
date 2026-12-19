@echo off
REM Fonda ishlayotgan botni to'xtatadi.
REM DIQQAT: avval autostart skripti (autostart_loop.ps1 / autostart_all.bat)
REM to'xtatiladi, keyin bot (main.py) o'chiriladi.
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'autostart_loop\.ps1|autostart_all\.bat' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^python' -and $_.CommandLine -match 'main\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"

REM Majburiy to'xtatishda bot atexit orqali resume yubora olmaydi - shuning
REM uchun Render userbotga darhol resume yuboramiz (kutishni kutmasin).
set "PY="
if exist "%~dp0.python_path" set /p PY=<"%~dp0.python_path"
if not defined PY set "PY=python"
if exist "%PY%" (
    "%PY%" "%~dp0resume_userbot.py"
) else (
    python "%~dp0resume_userbot.py"
)
echo Bot to'xtatildi.
