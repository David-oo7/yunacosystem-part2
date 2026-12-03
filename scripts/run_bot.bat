@echo off
REM Botni FONDA ishga tushiradi (yashirin, alohida jarayon).
REM Avval eski nusxalarni to'xtatamiz - ikkita bot bir vaqtda
REM ishlasa Telegram "Conflict" xatosi chiqadi.
REM Bu skript scripts/ ichida - loyiha ildizi bittasi yoqarida.
cd /d "%~dp0.."
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'autostart_loop\.ps1|autostart_all\.bat' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^python' -and $_.CommandLine -match 'main\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
REM 2 soniya - jarayonlar to'liq yopilishini kutamiz
powershell -NoProfile -Command "Start-Sleep 2"
call "%~dp0autostart_all.bat"
echo.
echo Bot VA kampanion fonda ishga tushdi (15 soniyalik tarmoq kutishidan keyin).
echo Holatini tekshirish: memory\bot.log
pause
