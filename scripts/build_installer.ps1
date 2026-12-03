# =============================================================
#  YUNA - o'rnatuvchi (.exe) qurish skripti.
#
#  Nima qiladi:
#    1) Loyihani stage papkaga nusxalaydi (maxfiy/majburiy bo'lmagan
#       narsalar tashlab ketiladi: .env, memory ma'lumotlari, __pycache__,
#       .git, android build papkalari, loglar)
#    2) BIZOLDI TEKSHIRUV: stage ichida API kalit qoldig'i bormi - bo'lsa
#       qurishni to'xtatadi (boshqa laptopga bizning kalitlar o'tmasin)
#    3) Yuna_Start.exe / Yuna_Stop.exe bo'lmasa csc.exe bilan quradi
#    4) Inno Setup (ISCC.exe) bilan dist\Yuna_Setup_<ver>.exe yasadadi
#
#  Ishga tushirish:
#    powershell -NoProfile -ExecutionPolicy Bypass -File scripts\build_installer.ps1
# =============================================================
param(
    [string]$Version = '1.0.0',
    [switch]$SkipSecretScan,
    [switch]$KeepStage,
    # Faqat stage+scan qadarini bajarib to'xtatadi (nima qayta qurilayotganini
    # tekshirish uchun - 5 daqiqalik ISCCni kutmasdan).
    [switch]$StageOnly
)

$ErrorActionPreference = 'Stop'
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Proj      = Split-Path -Parent $ScriptDir

$StageRoot = Join-Path $Proj 'installer\stage'
$Stage     = Join-Path $StageRoot 'Yuna'
$DistDir   = Join-Path $Proj 'dist'
$Iss       = Join-Path $Proj 'installer\Yuna.iss'

function Write-Step([string]$t) { Write-Host "`n==> $t" -ForegroundColor Cyan }

# ---------------------------------------------------------------
# 0) ISCC (Inno Setup compiler) qayerda?
# ---------------------------------------------------------------
Write-Step "Inno Setup qidirilmoqda"
$isccCandidates = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
)
$Iscc = $null
foreach ($c in $isccCandidates) { if (Test-Path $c) { $Iscc = $c; break } }
if (-not $Iscc) {
    Write-Host "ISCC.exe topilmadi. Inno Setup o'rnatilsin:" -ForegroundColor Red
    Write-Host "  winget install --id JRSoftware.InnoSetup -e"
    exit 1
}
Write-Host "  ISCC: $Iscc"

# ---------------------------------------------------------------
# 1) STAGE
# ---------------------------------------------------------------
Write-Step "Loyiha stage papkaga nusxalanmoqda: $Stage"
if (Test-Path $StageRoot) { Remove-Item $StageRoot -Recurse -Force }
New-Item -ItemType Directory -Path $Stage -Force | Out-Null

# /XD - papkalar, /XF - fayllar chetlanadi
$XD = @(
    '.git', '__pycache__', '.qoder', '.venv', 'venv', 'build', '.gradle',
    'node_modules', 'installer', 'dist', '.idea', '.vscode', '.ai-agent',
    '$RECYCLE.BIN', '.pytest_cache', '_tmp*'
)
# Ishga tushirishga umuman kerak bo'lmagan vaqtinchalik/spam papkalar.
# DIQQAT: /XD nomlari ROBOCOPY manba va MAQSAD yo'lidagi barcha papkalarga
# (katta/kichik harfdan qat'i nazar) tegishli - shuning uchun bu yerdagi
# nomlar maqsad papka nomi bilan ('Yuna') to'qnashmasligi kerak,
# to'qnashsa TO'LIQ YO'L bilan yoziladi.
foreach ($junk in @('aelira', '_tmp_qizasistent', '_tmp_v2')) {
    $junkPath = Join-Path $Proj $junk
    if (Test-Path $junkPath) { $XD += $junkPath }
}
$XF = @('.env', '*.log', '*.pyc', 'hs_err*', '~$*', 'Thumbs.db', '.DS_Store')
$XF += Get-ChildItem $Proj -Filter '_tmp*' -File -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name

robocopy $Proj $Stage /E /NFL /NDL /NJH /NJS /NP /XD @XD /XF @XF | Out-Null
if ($LASTEXITCODE -ge 8) { Write-Error "robocopy xato (code=$LASTEXITCODE)"; exit 1 }
$LASTEXITCODE = 0

# "memory" papkasida nafaqat ma'lumot, balki PYTHON MODULLARI ham bor
# (db.py, cloud.py, __init__.py). Ular o'chirilsa, yangi laptopda
# `import memory.db` buziladi - shuning uchun faqat MA'LUMOT o'chiriladi.
Write-Step "Har mashinaga tegishli holat fayllari tozalanmoqda"
$memStage = Join-Path $Stage 'memory'
if (Test-Path $memStage) {
    Get-ChildItem $memStage -Directory -Force -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Get-ChildItem $memStage -File -Force -ErrorAction SilentlyContinue |
        Where-Object { $_.Extension -ne '.py' } |
        Remove-Item -Force -ErrorAction SilentlyContinue
}
# Bo'sh holda ham muhim bo'lgan papkalar (kod ularni yozadi)
foreach ($d in @('memory', 'memory\music_cache', 'memory\camera',
                 'memory\screenshots', 'memory\face_login', 'music')) {
    New-Item -ItemType Directory -Path (Join-Path $Stage $d) -Force | Out-Null
}
# music/ ham hozirgi trek'larsiz boradi (kutubxona keyin to'ldiriladi)
Get-ChildItem (Join-Path $Stage 'music') -File -ErrorAction SilentlyContinue |
    Remove-Item -Force -ErrorAction SilentlyContinue

# Kompanion holati (deraza joyi, ism, eslatmalar, bosqinchi jurnali) - hammasi
# SHU mashina/xo'jaga tegishli. Yangi laptop kompanion o'z standartlaridan
# boshlashi uchun neytral config.json yozamiz.
$compStage = Join-Path $Stage 'companion_desktop'
if (Test-Path $compStage) {
    foreach ($junk in @('reminders.json', 'intruders.log', '.lockscreen_active')) {
        Remove-Item (Join-Path $compStage $junk) -Force -ErrorAction SilentlyContinue
    }
    $neutralCfg = @'
{
  "scale": 0.75,
  "on_top": true,
  "voice_enabled": true,
  "listen_music": true,
  "idle_sleep_seconds": 180
}
'@
    Set-Content -Path (Join-Path $compStage 'config.json') -Value $neutralCfg -Encoding UTF8
}

# Android: local.properties bu mashinaning SDK yo'lini saqlaydi - yollmaymiz
Remove-Item (Join-Path $Stage 'launcher_app\local.properties') -Force -ErrorAction SilentlyContinue
# Sug'urt: .env stage'ga hech qachon tushmasin (yuqoridagi /XF bilan birga)
Remove-Item (Join-Path $Stage '.env') -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path $Stage '.env.*.bak') -Force -ErrorAction SilentlyContinue

$sizeMB = [math]::Round((Get-ChildItem $Stage -Recurse -File | Measure-Object Length -Sum).Sum / 1MB, 1)
Write-Host "  Stage hajmi: $sizeMB MB"

# ---------------------------------------------------------------
# 2) BIZOLDI (secret) TEKSHIRUVI
# ---------------------------------------------------------------
if (-not $SkipSecretScan) {
    Write-Step "Maxfiy kalit qoldig'i tekshirilmoqda"
    # Aniq, uzun qiymatlarni izlaymiz - qisqa/sxolatli (fixture) satrlar
    # noto'g'ri aniqlanmasligi uchun minimal uzunlik kiritilgan.
    $patterns = @('sk-or-v1-[A-Za-z0-9]{32,}', 'gsk_[A-Za-z0-9]{40,}',
                  'atr_[A-Za-z0-9]{32,}', '\d{9,10}:AA[A-Za-z0-9_-]{30,}',
                  'AIza[0-9A-Za-z_\-]{32,}',
                  'SUPABASE_SERVICE_ROLE_KEY=[A-Za-z0-9_\-\.]{32,}')
    $hits = New-Object System.Collections.Generic.List[string]
    $exts = @('.py', '.txt', '.md', '.yaml', '.json', '.example', '.iss', '.ps1', '.bat', '.kt', '.kts')
    Get-ChildItem $Stage -Recurse -File | Where-Object {
        ($exts -contains $_.Extension) -and
        # Bu skriptning o'zida izlash andozalari (pattern) turadi - self-match,
        # tests/ ichidagi soxta kalitlar esa fixture.
        ($_.Name -ne 'build_installer.ps1') -and
        ($_.FullName -notmatch '\\tests\\')
    } |
        ForEach-Object {
            $file = $_
            foreach ($p in $patterns) {
                if (Select-String -Path $file.FullName -Pattern $p -Quiet -ErrorAction SilentlyContinue) {
                    $hits.Add("$($file.FullName.Substring($Stage.Length)) :: $p")
                }
            }
        }
    if ($hits.Count -gt 0) {
        Write-Host "TO'XTATILDI - stage ichida haqiqiy kalitga o'xshash satrlar:" -ForegroundColor Red
        $hits | ForEach-Object { Write-Host "  $_" }
        Write-Host "Yuvorilishi kerak bo'lsa: -SkipSecretScan (mas'uliyat sizda)" -ForegroundColor Yellow
        exit 2
    }
    Write-Host "  Toza: hech qanday kalit qoldig'i topilmadi"
}

if ($StageOnly) {
    Write-Host ""
    Write-Host "STAGE ONLY - o'rnatuvchi qurilmadi. Stage: $Stage" -ForegroundColor Yellow
    Write-Host "Tekshirib bo'lgach tozalash uchun: Remove-Item $StageRoot -Recurse -Force"
    exit 0
}

# ---------------------------------------------------------------
# 3) START/STOP EXE
# ---------------------------------------------------------------
Write-Step "Ishga tushirish/to'xtatish exe-lari"
foreach ($exe in @('Yuna_Start.exe', 'Yuna_Stop.exe')) {
    $target = Join-Path $Stage $exe
    if (Test-Path $target) { Write-Host "  mavjud: $exe"; continue }
    $srcExe = Join-Path $Proj $exe
    if (Test-Path $srcExe) {
        Copy-Item $srcExe $target
        Write-Host "  nusxalandi: $exe"
        continue
    }
    $builder = if ($exe -eq 'Yuna_Start.exe') { 'build_exe.bat' } else { 'build_stop_exe.bat' }
    $buildBat = Join-Path $Proj "scripts\$builder"
    if (Test-Path $buildBat) {
        Write-Host "  qurilmoqda ($builder)..."
        & cmd /c "`"$buildBat`"" | Out-Null
        if (Test-Path $srcExe) { Copy-Item $srcExe $target; Write-Host "  tayyor: $exe" }
    }
    if (-not (Test-Path $target)) {
        Write-Host "  DIQQAT: $exe yo'q - o'rnatuvchi baribir ishlaydi, lekin"
        Write-Host "          'Yuna - Boshlash' yorlig'i ishlamaydi."
    }
}

# ---------------------------------------------------------------
# 4) ISCC
# ---------------------------------------------------------------
Write-Step "O'rnatuvchi qurilmoqda (bu 5-20 daqiqa vaqt olishi mumkin)"
if (-not (Test-Path $DistDir)) { New-Item -ItemType Directory -Path $DistDir | Out-Null }
$isccArgs = @(
    "/DProjSource=$Stage",
    "/DOutputDir=$DistDir",
    "/DMyAppVersion=$Version",
    $Iss
)
& $Iscc @isccArgs
$code = $LASTEXITCODE
if ($code -ne 0) { Write-Error "ISCC xatosi (code=$code)"; exit 3 }

$out = Join-Path $DistDir "Yuna_Setup_$Version.exe"
if (Test-Path $out) {
    $mb = [math]::Round((Get-Item $out).Length / 1MB, 1)
    Write-Host "`nTAYYOR: $out ($mb MB)" -ForegroundColor Green
    Write-Host "Boshqa laptopga shu BITTA faylni olib boring: ikki marta bosing."
} else {
    Write-Host "Natija fayl topilmadi - ISCC chiqishini tekshiring" -ForegroundColor Red
}

if (-not $KeepStage) {
    Write-Step "Stage papka o'chirilmoqda"
    Remove-Item $StageRoot -Recurse -Force -ErrorAction SilentlyContinue
}
