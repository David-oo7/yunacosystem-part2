@echo off
REM ============================================================
REM AI Bot Agent - fonga ishga tushirish kirish nuqtasi.
REM Bu fayl bot siklini (autostart_loop.ps1) ALAHIDA, YASHIRIN
REM jarayonga aylantiradi va o'zi darhol tugaydi - ya'ni shu
REM oynani yopib qo'ysangiz ham bot ishlashda davom etadi.
REM Sikl botni (main.py) VA kampanionni birga ishga tushiradi.
REM Ikki marta ishga tushirsangiz - mutex tufayli ziddiyat bo'lmaydi.
REM ============================================================
REM Bu skript scripts/ ichida - loyiha ildizi uning BITTASI YOQARIDA.
set "SCRIPTS=%~dp0"
pushd "%~dp0.."
set "PROJ=%CD%"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process powershell -WindowStyle Hidden -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File \"%SCRIPTS%autostart_loop.ps1\"'"
REM ---- Kampanionni ham birga ishga tushiramiz (allaqachon bo'lmasa). ----
REM Buni aynan shu (to'g'ridan-to'g'ri) qatlamda bajaramiz: bir necha
REM yashirin ichki qatlam ichidan ko'tarilgan GUI barqaror ishlamasligi mumkin.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$c=Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^python' -and $_.CommandLine -match 'companion_desktop\\companion\.py' }; if(-not $c){ $pw='pythonw'; if(-not (Get-Command $pw -ErrorAction SilentlyContinue)){ $pw='python' }; Start-Process -FilePath $pw -ArgumentList 'companion_desktop\companion.py' -WorkingDirectory '%PROJ%' }"
echo Bot va kampanion fonga yuborildi (yashirin). Ushbu oynani yopishingiz mumkin.
popd
