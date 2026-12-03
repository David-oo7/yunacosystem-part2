# AI Bot Agent - Task Scheduler orqali avto-startni o'rnatadi/yangilaydi.
#
# Ikkita vazifa yaratiladi:
#   1) AI_Bot_Agent_Startup  — SYSTEM akkauntida, kompyuter yoqilganda (AtStartup)
#      BOT (main.py) ni ishga tushiradi. Qulf ekranida ham ishlaydi.
#   2) AI_Bot_Agent_Autostart — Foydalanuvchi kirganida (AtLogOn) bot + KAMPANION
#      birga ko'tariladi (autostart_loop.ps1). GUI uchun logon kerak.

# Reja vazifalari QAYSI python'ni ishlatsin? O'rnatuvchi (installer) buni
# AELIRA_PYTHON orqali ko'rsatadi - chunka per-user o'rnatilgan Python'ni
# SYSTEM akkaunti PATH'dan topa OLAMAYDI, shuning uchun TO'LIQ YO'L kerak.
param(
    [string]$PythonPath = ''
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
Write-Host "Ishlatiladigan python: $python"

if (-not (Test-Path $bat)) {
    Write-Error "autostart_all.bat topilmadi: $bat"; exit 1
}

# ---------------------------------------------------------------
# VAZIFA 1 — Bot SYSTEM akkauntida, startup da (qulf ekranida ham)
# ---------------------------------------------------------------
$actionBot = New-ScheduledTaskAction `
    -Execute $python `
    -Argument "`"$mainPy`"" `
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
    -Description "Yuna bot (main.py) - kompyuter yoqilganda SYSTEM akkauntida ishga tushadi (qulf ekranida ham)" `
    -Force | Out-Null

Write-Host "OK: 'AI_Bot_Agent_Startup' (SYSTEM, AtStartup) ro'yxatdan o'tdi."

# ---------------------------------------------------------------
# VAZIFA 2 — Bot + Kampanion, logon da (foydalanuvchi kirganda)
# ---------------------------------------------------------------
$actionAll = New-ScheduledTaskAction `
    -Execute 'cmd.exe' `
    -Argument "/c `"$bat`"" `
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

Register-ScheduledTask `
    -TaskName 'AI_Bot_Agent_Autostart' `
    -Action $actionAll `
    -Trigger $triggerLogon `
    -Settings $settingsAll `
    -RunLevel Highest `
    -Description "Yuna bot + kampanion - logon paytida birga ishga tushadi" `
    -Force | Out-Null

Write-Host "OK: 'AI_Bot_Agent_Autostart' (AtLogon + kampanion) ro'yxatdan o'tdi."
Write-Host ""
Write-Host "Tekshirish:"
Write-Host "  schtasks /query /tn AI_Bot_Agent_Startup   /v /fo LIST"
Write-Host "  schtasks /query /tn AI_Bot_Agent_Autostart /v /fo LIST"
