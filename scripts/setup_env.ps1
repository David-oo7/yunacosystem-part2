# =============================================================
#  YUNA - o'rnatuvchidan KEYIN ishlaydigan yordamchi skript.
#
#  Nima qiladi:
#    1) Python 3.12+ ni topadi (bo'lmasa o'rnatadi: winget yoki python.org)
#    2) pip paketlarini o'rnatadi (requirements.txt + requirements-desktop.txt)
#    3) .env yaratish - HAR BIR YANGI MASHINAGA NAV (quyida tushuntirilgan)
#    4) Reja vazifalarini (autostart) ro'yxatga oladi  [-Autostart]
#    5) Bot + kampanionni ishga tushiradi             [-Launch]
#
#  Ishga tushirish (maxsus o'rnatuvchi chaqiradi, qo'lda ham bo'ladi):
#    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup_env.ps1 -Autostart -Launch
#
#  Barcha yozuv: <loyiha>\memory\install_log.txt
# =============================================================
param(
    [string]$PythonPath = '',
    [switch]$SkipPip,
    [switch]$Autostart,
    [switch]$Launch,
    [switch]$Keys,
    # Majburian YANGI .env yaratish (eski fayl .bak ga ko'chiriladi)
    [switch]$ForceEnv,
    # Mavjud .env'ni umuman tegmaslik (hatto boshqa mashina belgisi bo'lsa ham)
    [switch]$KeepEnv
)

$ErrorActionPreference = 'Continue'
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Proj      = Split-Path -Parent $ScriptDir
$LogDir    = Join-Path $Proj 'memory'
if (-not (Test-Path $LogDir)) { New-Item -ItemType Directory -Path $LogDir | Out-Null }
$LogFile = Join-Path $LogDir 'install_log.txt'

function Log([string]$text) {
    $line = '{0} {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $text
    Write-Host $line
    Add-Content -Path $LogFile -Value $line -Encoding UTF8
}

Log "=== Yuna setup boshlandi. Loyiha: $Proj ==="

# ---------------------------------------------------------------
# 1) PYTHON
# ---------------------------------------------------------------
$pythonExe = $null

function Test-Python([string]$exe, [string]$args = '-c') {
    if (-not $exe) { return $false }
    try {
        $v = & $exe -c 'import sys;print("%d.%d" % sys.version_info[:2])' 2>$null
        if (-not $v) { return $false }
        $parts = ($v -join '').Split('.')
        if ($parts.Length -lt 2) { return $false }
        return ([int]$parts[0] -ge 3) -and ([int]$parts[1] -ge 10)
    } catch { return $false }
}

function Find-Python {
    if ($PythonPath -and (Test-Python $PythonPath)) { return $PythonPath }
    # py launcher orqali aniq versiyani so'raymiz
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        foreach ($ver in '3.12', '3.11', '3.13') {
            try {
                $home_ = & $py "-$ver" -c 'import sys;print(sys.executable)' 2>$null
                if ($home_ -and (Test-Path ($home_ -join '').Trim())) {
                    return ($home_ -join '').Trim()
                }
            } catch {}
        }
    }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and (Test-Python $cmd.Source)) { return $cmd.Source }
    # standart joylashuvlarni ko'ramiz
    foreach ($cand in @(
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:ProgramFiles\Python312\python.exe",
        "$env:ProgramFiles\Python 3.12\python.exe",
        "$env:ProgramFiles (x86)\Python312-32\python.exe")) {
        if (Test-Path $cand) { return $cand }
    }
    return $null
}

$pythonExe = Find-Python

if (-not $pythonExe) {
    Log "Python 3.10+ topilmadi - o'rnatishga urinamiz..."
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if ($winget) {
        Log "winget bilan Python.Python.3.12 o'rnatilmoqda"
        & winget install --id Python.Python.3.12 -e --silent --accept-package-agreements --accept-source-agreements | Out-Null
        $pythonExe = Find-Python
    }
    if (-not $pythonExe) {
        # Ikkala yo'l: python.org rasmiy o'rnatuvchisi
        $url  = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe'
        $dest = Join-Path $env:TEMP 'aelira_python_setup.exe'
        Log "Yuklab olinmoqda: $url"
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
            Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing
            Log "O'rnatilmoqda (tinch rejim, barcha foydalanuvchilar uchun)..."
            Start-Process -FilePath $dest -ArgumentList '/quiet', 'InstallAllUsers=1', 'PrependPath=1', 'Include_test=0', 'AppendPath=1' -Wait
            $pythonExe = Find-Python
        } catch {
            Log "Yuklab bo'lmadi: $($_.Exception.Message)"
        }
    }
}

if (-not $pythonExe) {
    Log "XATO: Python o'rnatib bo'lmadi. Qo'lda o'rnatib, skriptni qayta ishga tushiring."
    exit 2
}
Log "Python: $pythonExe"

# ---------------------------------------------------------------
# 2) PIP PAKETLAR
# ---------------------------------------------------------------
if (-not $SkipPip) {
    foreach ($req in 'requirements.txt', 'requirements-desktop.txt') {
        $reqPath = Join-Path $Proj $req
        if (-not (Test-Path $reqPath)) { Log "O'tkazib yuborildi (yo'q): $req"; continue }
        Log "pip install -r $req (bir necha daqiqa olishi mumkin)..."
        $ok = $false
        for ($try = 1; $try -le 2; $try++) {
            & $pythonExe -m pip install --disable-pip-version-check --upgrade -r $reqPath *>> $LogFile
            if ($LASTEXITCODE -eq 0) { $ok = $true; break }
            Log "  $try-urinishda xato (exit=$LASTEXITCODE) - qayta urinamiz"
            Start-Sleep -Seconds 5
        }
        if (-not $ok) { Log "DIQQAT: $req to'liq o'rnatilmagan bo'lishi mumkin" }
    }
    # edge-tts versiyasi muhim: eski 6.1.12 Microsoft'dan 403 oladi
    & $pythonExe -m pip install --disable-pip-version-check --upgrade "edge-tts>=7.3.1" *>> $LogFile
    Log "edge-tts tekshirildi (ovozli javob uchun 7.3.1+ kerak)"
}

# ---------------------------------------------------------------
# 3) .ENV - HAR BIR YANGI MASHINAGA NAV
# ---------------------------------------------------------------
# Talab: o'rnatuvchi ichida .env BO'LMAYDI (build_installer.ps1 uni chetlaydi).
# Shuning uchun har yangi laptopda shu yerda yangi, KALITLARI BO'SH .env
# yaratiladi va boshiga "# aelira-machine=<HOSTNAME>" belgisi qo'yiladi.
#
# Holatlar:
#   * .env yo'q            -> yangi .env (o'rnatuvchi holati)
#   * belgi = bu mashina    -> saqlanadi (keyinchalik -ForceEnv bilan mavjud
#                              kalitlar saqlab qolinib yangilanadi)
#   * belgi = boshqa mashina-> papka ko'chirilgan: eski .env .bak ga o'tkaziladi,
#                              yangi .env yaratiladi, kompanion holati tozalanadi
#   * belgi umuman yo'q     -> kalitlar saqlanadi, faqat belgi qo'shiladi

# .env boshidagi mashina belgisini o'qiydi (yo'q bo'lsa - bo'sh satr).
function Get-EnvMachine([string]$path) {
    if (-not (Test-Path $path)) { return '' }
    $hit = Select-String -Path $path -Pattern '^#\s*aelira-machine=(.+)$' |
        Select-Object -First 1
    if ($hit) { return $hit.Matches[0].Groups[1].Value.Trim() }
    return ''
}

# Shablon asosida kalitlari BO'SH yangi .env yaratadi.
function New-EnvFile([string]$path, [string]$templatePath, [string]$hostName) {
    $body = "TELEGRAM_BOT_TOKEN=`nALLOWED_USER_IDS=`nGROQ_API_KEY="
    if (Test-Path $templatePath) {
        $body = (Get-Content -Path $templatePath -Raw).TrimEnd()
    }
    $text = "# aelira-machine=$hostName" + [Environment]::NewLine + $body + [Environment]::NewLine
    Set-Content -Path $path -Value $text -Encoding UTF8
}

# Shablonda paydo bo'lgan, lekin mavjud .env'da yo'q kalit nomlarini qo'shadi
# (qiymatlari bo'sh holda) - yangi qo'shilgan imkoniyatlar eski o'rnatishda
# ham sozlash oynasida ko'rinishi uchun.
function Add-MissingKeys([string]$path, [string]$templatePath) {
    if (-not ((Test-Path $path) -and (Test-Path $templatePath))) { return 0 }
    $have = @()
    foreach ($l in Get-Content $path) {
        $s = $l.Trim()
        if ($s -and -not $s.StartsWith('#') -and $s.Contains('=')) { $have += $s.Split('=')[0].Trim() }
    }
    $added = @()
    foreach ($l in Get-Content $templatePath) {
        $s = $l.Trim()
        if ($s -and -not $s.StartsWith('#') -and $s.Contains('=')) {
            $k = $s.Split('=')[0].Trim()
            if ($have -notcontains $k) { $added += $s }
        }
    }
    if ($added.Count -gt 0) {
        Add-Content -Path $path -Value ""
        Add-Content -Path $path -Value "# --- shablondan qo'shilgan yangi kalitlar ---"
        foreach ($a in $added) { Add-Content -Path $path -Value $a }
    }
    return $added.Count
}

# Loyiha papkasi boshqa mashinadan ko'chirilgan bo'lsa: oldingi xo'jayinning
# kompanion holati (deraza joyi, ism, eslatmalar, qulf belgisi) o'chiriladi -
# yangi laptopning kompanioni o'z standartlaridan boshlaydi.
function Clear-MachineState {
    $comp = Join-Path $Proj 'companion_desktop'
    foreach ($f in @('config.json', 'reminders.json', 'intruders.log', '.lockscreen_active')) {
        $p = Join-Path $comp $f
        if (Test-Path $p) {
            Remove-Item $p -Force -ErrorAction SilentlyContinue
            Log "  tozalandi: companion_desktop\$f"
        }
    }
}

$envPath = Join-Path $Proj '.env'
$example = Join-Path $Proj '.env.example'
$hostName = if ($env:COMPUTERNAME) { $env:COMPUTERNAME } else { 'UNKNOWN' }
$stampHost = Get-EnvMachine $envPath

if ($KeepEnv -and (Test-Path $envPath)) {
    Log ".env -KeepEnv tufayli o'zgartirilmadi ($hostName)"
} elseif ($ForceEnv -or -not (Test-Path $envPath) -or ($stampHost -and $stampHost -ne $hostName)) {
    if (Test-Path $envPath) {
        $tag = if ($stampHost) { $stampHost } else { 'eski' }
        $bak = Join-Path $Proj (".env.from-$tag-$(Get-Date -Format 'yyyyMMdd-HHmmss').bak")
        Move-Item -Path $envPath -Destination $bak -Force
        Log "Eski .env saqlab qolindi: $(Split-Path $bak -Leaf)"
    }
    New-EnvFile $envPath $example $hostName
    Log "YANGI .env yaratildi (mashina: $hostName) - kalitlar bo'sh, egasi o'zi kiritadi"
    Clear-MachineState
} elseif (-not $stampHost) {
    $body = Get-Content -Path $envPath -Raw
    Set-Content -Path $envPath -Value ("# aelira-machine=$hostName" + [Environment]::NewLine + $body) -Encoding UTF8
    Log ".env mavjud edi (belgisiz) - kalitlar saqlandi, mashina belgisi qo'shildi"
} else {
    Log ".env bu mashinaga tegishli ($hostName) - kalitlar saqlandi"
}
$merged = Add-MissingKeys $envPath $example
if ($merged -gt 0) { Log "  shablondan $merged ta yangi kalit qo'shildi (qiymatlari bo'sh)" }

foreach ($d in 'music', 'memory', 'memory\music_cache') {
    $p = Join-Path $Proj $d
    if (-not (Test-Path $p)) { New-Item -ItemType Directory -Path $p | Out-Null }
}

# ---------------------------------------------------------------
# 4) KALITLAR OYNASI
# ---------------------------------------------------------------
if ($Keys) {
    Log "Kalitlar oynasi ochilmoqda..."
    Start-Process -FilePath $pythonExe -ArgumentList "`"$(Join-Path $ScriptDir 'key_setup.py')`"" -WorkingDirectory $Proj
}

# ---------------------------------------------------------------
# 5) AVTOSTART + ISHGA TUSHIRISH
# ---------------------------------------------------------------
if ($Autostart) {
    Log "Reja vazifalari ro'yxatga olinmoqda (python: $pythonExe)"
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $ScriptDir 'install_autostart.ps1') -PythonPath $pythonExe
}

if ($Launch) {
    Log "Bot + kampanion ishga tushirilmoqda..."
    Start-Process -FilePath (Join-Path $ScriptDir 'run_bot.bat') -WorkingDirectory $Proj -WindowStyle Hidden
}

Log "=== setup tugadi ==="
exit 0
