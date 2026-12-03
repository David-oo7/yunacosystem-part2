<#
.SYNOPSIS
    Kompyuterdagi .env faylidagi API kalitini USB orqali ulangan telefondagi
    Yuna Launcher'ga (debug build) APK'ga KIRITMASDAN yetkazadi.

.DESCRIPTION
    Nima uchun bunday? Yuna talabi: API kaliti kodda, resurslarda, APK ichida
    va loglarda bo'lmasligi kerak. Shuning uchun kalit Gradle'ga berilmaydi,
    balki ilovaning XUSUSIY katalogiga `adb run-as` orqali tashlanadi:

        <app data>/files/dev_ai_seed.txt   (vaqtinchalik, 600 ruxsat bilan)

    Ilova ishga tushganda (AppGraph.onStart -> DevKeySeed) faylni o'qiydi,
    kalitni EncryptedSharedPreferences'ga ko'chiradi va faylni o'chirib
    tashlaydi. Release build'da bu kod o'chiq (FLAG_DEBUGGABLE tekshiriladi).

    Base URL va model nomi ham shu fayl orqali yuboriladi - ular maxfiy emas,
    lekin loyihadagi HAQIQIY fayllardan o'qiladi (uydirilgan qiymat yo'q):
      * model   <- config.yaml  (masalan `groq_model: ...`)
      * base URL<- providers/<provider>_provider.py (`*_BASE_URL = "..."`)

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File launcher_app\scripts\seed_dev_key.ps1
    # config.yaml'dagi active_provider (groq) kaliti yuboriladi.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File launcher_app\scripts\seed_dev_key.ps1 -Provider openrouter
    # .env'dagi OPENROUTER_API_KEY + openrouter modeli/manzili yuboriladi.

.NOTES
    Kalit ekran GA CHIQARILMAYDI (faqat uzunligi yoziladi).
#>
[CmdletBinding()]
param(
    [string]$Provider = '',
    [string]$Package = 'com.yuna.launcher.debug',
    [string]$MainActivity = 'com.yuna.launcher.launcher.LauncherActivity',
    [string]$Serial = '',
    [string]$RepoRoot = ''
)

$ErrorActionPreference = 'Stop'

function Write-Step([string]$Message) { Write-Host "==> $Message" }
function Fail([string]$Message) { throw $Message }

# ---- 0. Yo'llar -------------------------------------------------------------
if (-not $RepoRoot) {
    # launcher_app/scripts -> launcher_app -> repo ildizi
    $RepoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
}
$envFile = Join-Path $RepoRoot '.env'
$configFile = Join-Path $RepoRoot 'config.yaml'
if (-not (Test-Path $envFile)) { Fail ".env topilmadi: $envFile" }
if (-not (Test-Path $configFile)) { Fail "config.yaml topilmadi: $configFile" }

# ---- 1. Provayderni tanlash ------------------------------------------------
# config.yaml: `key: value`
function Read-ConfigValue([string]$Path, [string]$Key) {
    $line = Select-String -Path $Path -Pattern "^\s*$Key\s*:\s*(.+?)\s*$" | Select-Object -First 1
    if (-not $line) { return '' }
    return $line.Matches[0].Groups[1].Value.Trim().Trim('"', "'")
}

# .env: `KEY=value` (ikki formatni ham qo'llab-quvvatlaymiz)
function Read-EnvValue([string]$Path, [string]$Key) {
    $line = Select-String -Path $Path -Pattern "^\s*$Key\s*[=:]\s*(.+?)\s*$" | Select-Object -First 1
    if (-not $line) { return '' }
    return $line.Matches[0].Groups[1].Value.Trim().Trim('"', "'")
}

if (-not $Provider) {
    $Provider = Read-ConfigValue -Path $configFile -Key 'active_provider'
}
if (-not $Provider) { Fail "active_provider aniqlanmadi, -Provider bilan bering (groq|openrouter)" }
$Provider = $Provider.ToLower()

$providerPy = Join-Path $RepoRoot "providers\$($Provider)_provider.py"
if (-not (Test-Path $providerPy)) { Fail "Provider fayli yo'q: $providerPy" }

$envKey = Read-EnvValue -Path $envFile -Key "$($Provider.ToUpper())_API_KEY"
if (-not $envKey) { Fail "$($Provider.ToUpper())_API_KEY .env ichida bo'sh yoki yo'q" }

$model = Read-ConfigValue -Path $configFile -Key "$($Provider)_model"
if (-not $model) { Write-Warning "$($Provider)_model config.yaml'da yo'q - model yuborilmaydi" }

$baseUrlLine = Select-String -Path $providerPy -Pattern '^[A-Z0-9_]*BASE_URL\s*=\s*["'']([^"'']+)["'']' |
    Select-Object -First 1
if (-not $baseUrlLine) { Fail "$providerPy ichida BASE_URL topilmadi" }
$baseUrl = $baseUrlLine.Matches[0].Groups[1].Value

Write-Step "Provayder: $Provider | base URL: $baseUrl | model: $(if ($model) { $model } else { '-' })"
Write-Step "Kalit: $($Provider.ToUpper())_API_KEY uzunligi=$($envKey.Length) (o'zi chop etilmaydi)"

# ---- 2. adb ga ulanish ------------------------------------------------------
$adbArgs = @()
if ($Serial) { $adbArgs += @('-s', $Serial) }

function Invoke-Adb {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$AdbCommand)
    & adb @adbArgs @AdbCommand
}

$devices = (Invoke-Adb devices) | Select-Object -Skip 1 | Where-Object { $_ -match '\bdevice\b' }
if (-not $devices) { Fail "adb'da ulangan qurilma yo'q (USB debugging ni tekshiring)" }
# `--user 0` shart: ba'zi Transsion qurilmalarida "Juft xotira" (user 999)
# sababli foydalanuvchisiz pm/am chaqiruvi SecurityException beradi.
if ((Invoke-Adb shell pm list packages --user 0 $Package) -notmatch [regex]::Escape($Package)) {
    Fail "$Package o'rnatilmagan - avval debug APK'ni o'rnating (assembleDebug + installDebug)"
}

# ---- 3. Seed faylini yuborish ----------------------------------------------
$tmpLocal = Join-Path $env:TEMP ("yuna_seed_{0}.txt" -f [guid]::NewGuid().ToString('N'))
$devTmp = '/data/local/tmp/dev_ai_seed.txt'
try {
    $content = "base_url=$baseUrl`nmodel=$model`napi_key=$envKey`n"
    # ASCII - BOM va kodlash muammosi bo'lmasin.
    [System.IO.File]::WriteAllText($tmpLocal, $content, [System.Text.Encoding]::ASCII)

    Invoke-Adb push $tmpLocal $devTmp | Out-Null
    Write-Step "Ilova xususiy katalogiga ko'chirildi (run-as)"
    # `files/` katalogi yangi o'rnatilganda hali bo'lmasligi mumkin - yaratamiz.
    $copy = Invoke-Adb shell "run-as $Package sh -c 'mkdir -p files && chmod 700 files && cp $devTmp files/dev_ai_seed.txt && chmod 600 files/dev_ai_seed.txt && ls -l files/dev_ai_seed.txt'"
    if ($LASTEXITCODE -ne 0 -or "$copy" -notmatch 'dev_ai_seed.txt') {
        Fail "run-as orqali ko'chirish amalga oshmadi:`n$copy"
    }
}
finally {
    # Kompyuterdagi vaqtinchalik nusxa ham, /data/local/tmp ham qolmasin.
    Remove-Item $tmpLocal -Force -ErrorAction SilentlyContinue
    Invoke-Adb shell "rm $devTmp" | Out-Null
}

# ---- 4. Ilovani qayta ishga tushirish (seed shunda o'qiladi) ---------------
Write-Step 'Ilova qayta ishga tushirildi - seed importi kutilmoqda'
Invoke-Adb shell am force-stop --user 0 $Package | Out-Null
Invoke-Adb logcat -c | Out-Null
# monkey --user ni qo'llab-quvvatlamaydi - am start bilan aniq ochamiz.
Invoke-Adb shell am start --user 0 -n "$Package/$MainActivity" | Out-Null
Start-Sleep -Seconds 6

# ---- 5. Tekshirish ----------------------------------------------------------
$log = Invoke-Adb shell "logcat -d -s YunaDevSeed"
Write-Step "YunaDevSeed logi:`n$log"
$left = Invoke-Adb shell "run-as $Package ls files/dev_ai_seed.txt"
if ("$left" -match 'dev_ai_seed.txt') {
    Write-Warning "Seed fayli hali ham mavjud - import bo'lmagan bo'lishi mumkin (logni ko'ring)"
} else {
    Write-Step "Seed fayli o'chirildi - kalit shifrlangan xotirada"
}
Write-Step 'Tayyor. Tekshirish: Sozlamalar > AI provayder > "Sinov" tugmasi'
