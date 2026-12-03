@echo off
REM ============================================================
REM Yuna_Stop.exe ni qayta kompilyatsiya qiladi.
REM Windows'ning o'z .NET Framework csc.exe si ishlatiladi -
REM hech qanday qo'shimcha paket (PyInstaller va h.k.) kerak emas.
REM Loyiha ildizidagi Yuna_Stop.exe ni bosib bot + kampanionni
REM bir vaqtda to'xtatasiz.
REM ============================================================
setlocal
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
  /out:Yuna_Stop.exe scripts\stopper.cs
if errorlevel 1 (
  echo [XATO] kompilyatsiya bolmadi.
  popd
  exit /b 1
)
echo [OK] Yuna_Stop.exe yangilandi: %CD%\Yuna_Stop.exe
popd
endlocal
