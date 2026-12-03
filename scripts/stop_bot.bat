@echo off
REM Fonda ishlayotgan botni to'xtatadi.
REM DIQQAT: avval autostart sikli (autostart_loop.ps1 / autostart_all.bat)
REM o'ldiriladi, aks holda u 10 soniyadan keyin botni qayta ko'tarib yuboradi.
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'autostart_loop\.ps1|autostart_all\.bat' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^python' -and $_.CommandLine -match 'main\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
echo Bot to'xtatildi.
