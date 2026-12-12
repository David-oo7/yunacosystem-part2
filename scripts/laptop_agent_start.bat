@echo off
rem Laptop agentni qo'lda ishga tushirish (konsol ko'rinadi).
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m laptop_agent
) else (
    python -m laptop_agent
)
pause
