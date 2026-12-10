# AI Bot Agent - Task Scheduler orqali avto-startni o'rnatadi/yangilaydi.
#
# Ikkita vazifa yaratiladi:
#   1) AI_Bot_Agent_Startup  — SYSTEM akkauntida, kompyuter yoqilganda (AtStartup)
#      botni (main.py) BIR MARTA ishga tushiradi (autostart_loop.ps1).
#      Qayta ko'tarish sikli yo'q. Qulf ekranida ham ishlaydi.
#   2) AI_Bot_Agent_Autostart — Foydalanuvchi kirganida (AtLogOn) faqat
#      KAMPANION (GUI) ko'tariladi. Bot 1-vazifada yuritiladi - ikki sikl
#      ochilsa ikkalasi bot qulfi uchun kurashadi.

# Reja vazifalari QAYSI python'ni ishlatsin? O'rnatuvchi (installer) buni
# AELIRA_PYTHON orqali ko'rsatadi - chunka per-user o'rnatilgan Python'ni
# SYSTEM akkaunti PATH'dan topa OLAMAYDI, shuning uchun TO'LIQ YO'L kerak.
param(
    [string]$PythonPath = '',
    # -NoRestart: faqat vazifalarni ro'yxatdan o'tkazadi, hoziroq ishga
    # tushirmaydi va mavjud bot nusxalarini to'xtatmaydi.
    [switch]$NoRestart
)

$ErrorActionPreference = 'Stop'

$identity  = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "Elevatsiya kerak - UAC so'rovi chiqadi..."
    Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File',$PSCommandPath,'-PythonPath',$PythonPath -Wait
    exit 0
}

$scriptsDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$proj       = Split-Path -Parent $scriptsDir
$bat        = Join-Path $scriptsDir 'autostart_all.bat'
if ($PythonPath -and (Test-Path $PythonPath)) {
    $python = (Resolve-Path $PythonPath).Path
} else {
    $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
    $python    = if ($pythonCmd) { $pythonCmd.Source } else { 'python' }
}
$mainPy     = Join-Path $proj 'main.py'
$loop       = Join-Path $scriptsDir 'autostart_loop.ps1'
Write-Host "Ishlatiladigan python: $python"

# SYSTEM akkaunti per-user Python'ni PATH'dan topa olmaydi - yo'lni faylga
# yozib qo'yamiz, autostart_loop.ps1 shu yerdan o'qiydi.
Set-Content -Path (Join-Path $scriptsDir '.python_path') -Value $python -Encoding ASCII -NoNewline

if (-not (Test-Path $bat)) {
    Write-Error "autostart_all.bat topilmadi: $bat"; exit 1
}

# ---------------------------------------------------------------
# VAZIFA 1 — Bot SYSTEM akkauntida, startup da (qulf ekranida ham)
# ---------------------------------------------------------------
# main.py'ni skript ichida ishga tushiramiz: skript python yo'lini topadi va
# botni BIR MARTA ko'taradi. Takroriy nusxa Global mutex + memory\.bot.lock
# bilan to'xtatiladi.
$actionBot = New-ScheduledTaskAction `
    -Execute 'powershell.exe' `
    -Argument ("-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$loop`"") `
    -WorkingDirectory $proj

$triggerBoot = New-ScheduledTaskTrigger -AtStartup
# 20 soniya kechikish — tarmoq adapteri tayyor bo'lishi uchun
$triggerBoot.Delay = 'PT20S'

$settingsBot = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit ([TimeSpan]::Zero)
$settingsBot.Hidden = $true

# SYSTEM akkauntida ishlatish — qulf ekranida ham ishlaydi
$principal_system = New-ScheduledTaskPrincipal `
    -UserId "NT AUTHORITY\SYSTEM" `
    -LogonType ServiceAccount `
    -RunLevel Highest

Register-ScheduledTask `
    -TaskName 'AI_Bot_Agent_Startup' `
    -Action $actionBot `
    -Trigger $triggerBoot `
    -Settings $settingsBot `
    -Principal $principal_system `
    -Description "Yuna bot (main.py) - kompyuter yoqilganda SYSTEM akkauntida bir marta ishga tushadi (qulf ekranida ham)" `
    -Force | Out-Null

Write-Host "OK: 'AI_Bot_Agent_Startup' (SYSTEM, AtStartup) ro'yxatdan o'tdi."

# ---------------------------------------------------------------
# VAZIFA 2 — Kampanion (GUI), logon da (foydalanuvchi kirganda)
# Bot bu yerda TAKRORLANMAYDI: uni 1-vazifa (SYSTEM sikl) yuritadi.
# Ilgari ikkita sikl ochilib, ular memory\.bot.lock uchun kurashardi va
# yutqazgani har 10 soniyada bekorga qayta urinardi.
# ---------------------------------------------------------------
$companionBat = Join-Path $scriptsDir 'run_companion.bat'
$actionAll = New-ScheduledTaskAction `
    -Execute 'cmd.exe' `
    -Argument "/c `"$companionBat`"" `
    -WorkingDirectory $proj

$triggerLogon = New-ScheduledTaskTrigger -AtLogOn
$triggerLogon.Delay = 'PT15S'

$settingsAll = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit ([TimeSpan]::Zero)
$settingsAll.Hidden = $true

# DIQQAT: -RunLevel Highest BU YERDA YO'Q. Kampanion - GUI (PySide6).
# Administrator tokenida ko'tarilgan pythonw oynasi osilib qoladi
# (Event Log: "Application Hang: pythonw.exe", AppHangB1), shuning uchun
# oddiy foydalanuvchi darajasida ishga tushiriladi.
Register-ScheduledTask `
    -TaskName 'AI_Bot_Agent_Autostart' `
    -Action $actionAll `
    -Trigger $triggerLogon `
    -Settings $settingsAll `
    -Description "Yuna kampanioni (GUI) - foydalanuvchi kirganda ishga tushadi. Botni AI_Bot_Agent_Startup yuritadi." `
    -Force | Out-Null

Write-Host "OK: 'AI_Bot_Agent_Autostart' (AtLogon + kampanion) ro'yxatdan o'tdi."

# ---------------------------------------------------------------
# ISHGA TUSHIRISH — mavjud (eski/qo'lda ochilgan) nusxalarni to'xtatib,
# yangi vazifalarni hoziroq ko'taramiz. Aks holda keyingi rebootgacha
# hech narsa o'zgarmaydi va eski nusxa bilan qulf uchun kurash boshlanadi.
# ---------------------------------------------------------------
if (-not $NoRestart) {
    Write-Host ""
    Write-Host "Eski nusxalar to'xtatilmoqda..."
    Stop-ScheduledTask -TaskName 'AI_Bot_Agent_Startup'   -ErrorAction SilentlyContinue
    Stop-ScheduledTask -TaskName 'AI_Bot_Agent_Autostart' -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process |
        Where-Object { $_.CommandLine -match 'autostart_loop\.ps1|autostart_all\.bat' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    # Bot + kampanion jarayonlari. SYSTEM nusxasi ham to'xtatiladi
    # (skript administrator sifatida ishlayapti).
    Get-CimInstance Win32_Process |
        Where-Object { $_.Name -match '^python' -and $_.CommandLine -match 'main\.py|companion\.py' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 2

    Start-ScheduledTask -TaskName 'AI_Bot_Agent_Startup'
    Start-ScheduledTask -TaskName 'AI_Bot_Agent_Autostart'
    Write-Host "Vazifalar hoziroq ishga tushirildi (bot + kampanion)."
}

Write-Host ""
Write-Host "Tekshirish:"
Write-Host "  schtasks /query /tn AI_Bot_Agent_Startup   /v /fo LIST"
Write-Host "  schtasks /query /tn AI_Bot_Agent_Autostart /v /fo LIST"
