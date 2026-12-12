# Yuna laptop agentini Windows Task Scheduler'ga qo'shadi.
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/install_agent_autostart.ps1
# Agent kompyuter yoqilganda (foydalanuvchi kirganda) konsolsiz ishga tushadi.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$candidates = @(
    (Join-Path $root ".venv\Scripts\pythonw.exe"),
    (Join-Path $root "venv\Scripts\pythonw.exe")
)
$pythonw = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $pythonw) {
    $found = Get-Command pythonw.exe -ErrorAction SilentlyContinue
    if ($found) { $pythonw = $found.Source }
}
if (-not $pythonw) {
    Write-Error "pythonw.exe topilmadi. Python o'rnatilganini tekshiring."
}

$action = New-ScheduledTaskAction -Execute $pythonw -Argument "-m laptop_agent" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName "YunaLaptopAgent" -Action $action -Trigger $trigger -Settings $settings -Description "Yuna laptop agent (cloud bilan aloqa)" -Force | Out-Null
Write-Host "Tayyor: 'YunaLaptopAgent' vazifasi qo'shildi."
Write-Host "Python: $pythonw"
Write-Host "Log: $root\memory\agent.log"
