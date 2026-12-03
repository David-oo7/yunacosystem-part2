@echo off
REM YUNA agent'ni qo'lda ishga tushiradi (ko'rinadigan konsolda).
REM .env'da AELIRA_ROLE=agent bo'lishi shart. Bu skript scripts/ ichida -
REM loyiha ildizi bittasi yoqarida.
cd /d "%~dp0.."

set "PY=venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

echo Agent ishga tushmoqda (Ctrl+C bilan to'xtatish)...
echo.
"%PY%" main.py
pause
