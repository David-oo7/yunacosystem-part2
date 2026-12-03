@echo off
REM ============================================================
REM Yuna - kalitlarni sozlash oynasini ochadi (.env).
REM O'rnatuvchi (installer) buni ishga tushiradi va Start menyuda
REM yorliq bor. Grafik oyna ochilmasa konsol rejimiga o'tadi.
REM ============================================================
cd /d "%~dp0.."
set "PY=python"
where python >nul 2>&1 || set "PY=py -3.12"
%PY% scripts\key_setup.py
if errorlevel 1 (
    echo.
    echo Oyna ochilmadi - konsol rejimi sinab ko'riladi...
    py -3.12 scripts\key_setup.py --cli 2>nul || python scripts\key_setup.py --cli
)
pause
