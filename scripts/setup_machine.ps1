# YUNA - bir marta o'rnatish skripti (har bir laptop uchun).
# Venv yaratadi, bog'liqliklarni o'rnatadi, .env yaratadi va rolni so'raydi.
# Ishga tushirish (loyiha ildizida):
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_machine.ps1

$ErrorActionPreference = 'Stop'

# Loyiha ildizi (scripts/ bittasi yoqarida)
$scriptsDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $scriptsDir
Set-Location $root
Write-Host "Loyiha ildizi: $root"

# 1) Rolni so'raymiz
Write-Host ""
Write-Host "Qaysi rol bilan ishga tushasiz?" -ForegroundColor Cyan
Write-Host "  1 = hub    (admin laptop - Telegram + LLM + boshqaruv)"
Write-Host "  2 = agent  (boshqa laptop - faqat hub buyruqlarini bajaradi)"
$roleChoice = Read-Host "Tanlov (1/2)"
if ($roleChoice -eq '2') { $role = 'agent' } else { $role = 'hub' }
Write-Host "Rol tanlandi: $role" -ForegroundColor Green

# 2) Python'ni topamiz
$python = 'C:\Users\David_0458\AppData\Local\Programs\Python\Python312\python.exe'
if (-not (Test-Path $python)) { $python = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $python) { throw "Python topilmadi. Python 3.11+ o'rnatib qayta urinink." }
Write-Host "Python: $python"

# 3) Virtualenv
$venvDir = Join-Path $root 'venv'
if (-not (Test-Path (Join-Path $venvDir 'Scripts\python.exe'))) {
    Write-Host "Venv yaratilmoqda..." -ForegroundColor Cyan
    & $python -m venv $venvDir
}
$venvPy = Join-Path $venvDir 'Scripts\python.exe'
$venvPip = Join-Path $venvDir 'Scripts\python.exe'
& $venvPy -m pip install --upgrade pip

# 4) Bog'liqliklar
Write-Host "Bog'liqliklar o'rnatilmoqda (requirements.txt)..." -ForegroundColor Cyan
& $venvPy -m pip install -r (Join-Path $root 'requirements.txt')
if ($role -eq 'hub') {
    # Hub (admin) laptopda kampanion GUI ham kerak
    $desk = Join-Path $root 'requirements-desktop.txt'
    if (Test-Path $desk) {
        Write-Host "Desktop bog'liqliklari o'rnatilmoqda..." -ForegroundColor Cyan
        & $venvPy -m pip install -r $desk
    }
} else {
    Write-Host "Agent: desktop/qo'shimcha GUI bog'liqliklari o'tkazib yuborildi." -ForegroundColor DarkGray
}

# 5) .env yaratish (nusxa: .env.example)
$envPath = Join-Path $root '.env'
$envExample = Join-Path $root '.env.example'
if (-not (Test-Path $envPath)) {
    if (Test-Path $envExample) {
        Copy-Item $envExample $envPath
        Write-Host ".env yaratildi (.env.example'dan nusxa)." -ForegroundColor Green
    } else {
        New-Item -ItemType File -Path $envPath | Out-Null
        Write-Host ".env yaratildi (bo'sh)." -ForegroundColor Yellow
    }
} else {
    Write-Host ".env allaqachon mavjud - o'zgartirilmadi." -ForegroundColor DarkGray
}

# 6) Rol/sozlamalarni .env'ga yozish (mavjud kalitlarni buzmagan holda)
function Set-EnvValue([string]$path, [string]$key, [string]$value) {
    $lines = @()
    if (Test-Path $path) { $lines = @(Get-Content $path) }
    $found = $false
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i] -match "^\s*$([regex]::Escape($key))\s*=") {
            $lines[$i] = "$key=$value"; $found = $true; break
        }
    }
    if (-not $found) { $lines += "$key=$value" }
    Set-Content -Path $path -Value $lines -Encoding UTF8
}

$deviceName = Read-Host "Ushbu qurilma nomi (masalan: Office-laptop, UX-laptop)"
if (-not $deviceName) { $deviceName = $env:COMPUTERNAME }
Set-EnvValue $envPath 'AELIRA_ROLE' $role
Set-EnvValue $envPath 'DEVICE_NAME' $deviceName

if ($role -eq 'agent') {
    Write-Host ""
    Write-Host "Agent hub'ga ulanishi uchun ma'lumotlar kerak:" -ForegroundColor Cyan
    $hubHost = Read-Host "HUB_HOST (admin laptop Tailscale IPv4, masalan 100.101.102.103)"
    $hubPort = Read-Host "HUB_PORT (bo'sh qoldirsang 8790)"
    if (-not $hubPort) { $hubPort = '8790' }
    $agentToken = Read-Host "AGENT_TOKEN (hub bilan bir xil maxfiy kalit)"
    Set-EnvValue $envPath 'HUB_HOST' $hubHost
    Set-EnvValue $envPath 'HUB_PORT' $hubPort
    Set-EnvValue $envPath 'AGENT_TOKEN' $agentToken
} else {
    Write-Host ""
    $agentToken = Read-Host "AGENT_TOKEN (agent'lar bilan bo'lishadigan maxfiy kalit)"
    if (-not $agentToken) {
        $agentToken = & $venvPy -c "import secrets;print(secrets.token_hex(32))"
        Write-Host "Bo'sh bo'lgani uchun avtomatik yaratildi: $agentToken" -ForegroundColor Yellow
        Write-Host "Bu kalitni agent laptoplardagi AGENT_TOKEN ga ham yozing!" -ForegroundColor Cyan
    }
    Set-EnvValue $envPath 'AGENT_TOKEN' $agentToken
    Write-Host ""
    Write-Host "ESLATMA: hub rolda TELEGRAM_BOT_TOKEN, ALLOWED_USER_IDS va LLM"
    Write-Host "kalitlari (.env'da) to'ldirilgan bo'lishi shart."
}

# 7) Avto-start (logon paytida) - mavjud skriptni takroran ishlatamiz
Write-Host ""
$installAutostart = Read-Host "Logon paytida avtomatik ishga tushirish o'rnatilsinmi? (y/N)"
if ($installAutostart -match '^[yY]') {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $scriptsDir 'install_autostart.ps1')
}

Write-Host ""
Write-Host "TAYYOR." -ForegroundColor Green
Write-Host "Ishga tushirish: $venvPy main.py   (rol: $role)"
Write-Host "Yoki agent'ni qo'lda: scripts\run_agent.bat"
