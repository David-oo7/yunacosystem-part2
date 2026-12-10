@echo off
REM Yuna // Kampanionni ishga tushiradi (konsolsiz: pythonw).
REM Yagona kampanion: companion_desktop\companion.py (PySide6).
REM Bu skript scripts/ ichida - loyiha ildizi bittasi yoqarida.
REM Task Scheduler shu faylni chaqiradi, shuning uchun python yo'li
REM PATH'ga tayanmasligi kerak: avval venv, keyin scripts\.python_path.
set "SCRIPTS=%~dp0"
pushd "%~dp0.."
set "PROJ=%CD%"
set "LOG=%PROJ%\memory\companion_stdout.log"

REM Allaqachon ishlayaptimi? Ikkinchi GUI ochilmasin.
for /f %%C in ('powershell -NoProfile -Command "(Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'companion_desktop..companion\.py' } | Measure-Object).Count"') do set "RUNNING=%%C"
if not "%RUNNING%"=="0" (
    echo [%DATE% %TIME%] kampanion allaqachon ishlayapti - yangi nusxa ochilmadi >> "%LOG%"
    popd
    exit /b 0
)

set "PYW="
if exist "venv\Scripts\pythonw.exe" set "PYW=%PROJ%\venv\Scripts\pythonw.exe"
if not defined PYW if exist "%SCRIPTS%.python_path" set /p PYW=<"%SCRIPTS%.python_path"
if defined PYW set "PYW=%PYW:python.exe=pythonw.exe%"
if defined PYW if not exist "%PYW%" set "PYW="
if not defined PYW where pythonw >nul 2>&1 && set "PYW=pythonw"
if not defined PYW where python >nul 2>&1 && set "PYW=python"
if not defined PYW (
    echo [%DATE% %TIME%] XATO: python topilmadi >> "%LOG%"
    popd
    exit /b 1
)

echo [%DATE% %TIME%] kampanion ishga tushirilmoqda: %PYW% >> "%LOG%"
start "" "%PYW%" "companion_desktop\companion.py"
popd
