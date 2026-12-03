@echo off
REM ============================================================
REM Yuna_Start.exe ni qayta kompilyatsiya qiladi.
REM Windows'ning o'z .NET Framework csc.exe si ishlatiladi -
REM hech qanday qo'shimcha paket (PyInstaller va h.k.) kerak emas.
REM Loyiha ildizidagi Yuna_Start.exe ni ikki marta bosib
REM bot + kampanionni birga ishga tushirasiz.
REM ============================================================
setlocal
set "SCRIPTS=%~dp0"
pushd "%~dp0.."
set "CSC=C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" (
  echo [XATO] csc.exe topilmadi: %CSC%
  popd
  exit /b 1
)
"%CSC%" /nologo /target:winexe ^
  /win32icon:resources\aelira.ico ^
  /reference:System.Management.dll /reference:System.Windows.Forms.dll ^
  /out:Yuna_Start.exe scripts\launcher.cs
if errorlevel 1 (
  echo [XATO] kompilyatsiya bolmadi.
  popd
  exit /b 1
)
echo [OK] Yuna_Start.exe yangilandi: %CD%\Yuna_Start.exe
popd
endlocal
