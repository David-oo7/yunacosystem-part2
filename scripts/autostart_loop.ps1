# AI Bot Agent - yagona nusxali, alohida (detached) foni ishga tushirish sikli.
# Bu skript OWN hidden console'da ishlaydi (Start-Process -WindowStyle Hidden
# orqali), shuning uchun istalgan ochiq oynani yopib qo'ysangiz ham bot
# o'lmaydi. Global mutex ikkinchi nusxa ishga tushishining oldini oladi
# (ikkita bot bir vaqtda ishlasa Telegram "Conflict" xatosi chiqadi).

$ErrorActionPreference = 'Continue'

# Skript papkasi (absolyut yo'l). Bu skript scripts/ ichida - loyiha ildizi
# uning BITTASI YOQARIDASIDA joylashgan (main.py, memory/ shu yerda).
$scriptPath = $MyInvocation.MyCommand.Path
if (-not [System.IO.Path]::IsPathRooted($scriptPath)) {
    $scriptPath = Join-Path (Get-Location) $scriptPath
}
$scriptsDir = Split-Path -Parent $scriptPath
$root = Split-Path -Parent $scriptsDir
Set-Location $root

$mutex = New-Object System.Threading.Mutex($true, 'Global\AiBotAgentAutostartMutex')
if (-not $mutex.WaitOne(0)) {
    # Boshqa autostart sikli allaqachon ishlayapti - chiqib ketamiz
    exit 0
}

$outLog = Join-Path $root 'memory\bot_stdout.log'
New-Item -ItemType Directory -Force -Path (Split-Path $outLog) | Out-Null
# stdout nusxa jurnal katta bo'lib ketmasligi uchun startda tozalanadi
# (asosiy log: memory\bot.log - u avtomatik aylanadi)
if ((Test-Path $outLog) -and ((Get-Item $outLog).Length -gt 1MB)) {
    Clear-Content $outLog
}
Add-Content $outLog "----- autostart_loop boshlandi $(Get-Date) -----"

# Tarmoq (WiFi) tayyor bo'lishi uchun ~15 soniya kutamiz
Start-Sleep -Seconds 15

$python = 'C:\Users\David_0458\AppData\Local\Programs\Python\Python312\python.exe'
if (-not (Test-Path $python)) { $python = (Get-Command python -ErrorAction SilentlyContinue).Source }
if (-not $python) { Add-Content $outLog 'python topilmadi!'; exit 1 }

# Eslatma: KAMPANION bu yerda (yashirin sikl ichida) EMAS, balki
# autostart_all.bat'da TO'G'RIDAN-TO'G'RI ishga tushiriladi - chunki
# bir necha yashirin qatlam ichidan ko'tarilgan GUI ba'zan barqaror
# ishlamaydi (derman yopilib ketadi).

while ($true) {
    # cmd qayta yo'naltirish - toza jurnal (PS xato-shovqinisiz)
    & cmd /c ('"' + $python + '" "' + (Join-Path $root 'main.py') + '" >> "' + $outLog + '" 2>&1')
    # Bot to'xtasa - 10 soniyadan keyin qayta ko'taramiz
    Add-Content $outLog "----- main.py to'xtadi $(Get-Date), 10s dan keyin qayta boshlanadi -----"
    Start-Sleep -Seconds 10
    if ((Get-Item $outLog -ErrorAction SilentlyContinue).Length -gt 2MB) { Clear-Content $outLog }
}
