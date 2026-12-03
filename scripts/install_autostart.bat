@echo off
REM Avtomatik ishga tushirishni o'rnatadi/yangilaydi (Task Scheduler vazifasi).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_autostart.ps1"
pause
