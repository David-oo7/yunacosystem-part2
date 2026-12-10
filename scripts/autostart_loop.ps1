# AI Bot Agent - botni BIR MARTA ishga tushiradi (qayta ko'tarish sikli YO'Q).
# Bu skript OWN hidden console'da ishlaydi (Start-Process -WindowStyle Hidden
# orqali). Global mutex ikkinchi nusxa ishga tushishining oldini oladi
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

# Python yo'li: (1) o'rnatuvchi yozgan scripts\.python_path, (2) odatiy joy,
# (3) PATH. SYSTEM akkauntida PATH ko'pincha foydalanuvchi Python'ini
# ko'rmaydi - shuning uchun .python_path eng ishonchli manba.
$pythonFile = Join-Path $scriptsDir '.python_path'
$python = ''
if (Test-Path $pythonFile) {
    $python = (Get-Content $pythonFile -Raw).Trim()
}
if (-not $python -or -not (Test-Path $python)) {
    $python = 'C:\Users\David_0458\AppData\Local\Programs\Python\Python312\python.exe'
}
if (-not (Test-Path $python)) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    $python = if ($cmd) { $cmd.Source } else { '' }
}
if (-not $python) { Add-Content $outLog 'python topilmadi!'; exit 1 }

# Eslatma: KAMPANION bu yerda (yashirin sikl ichida) EMAS, balki
# autostart_all.bat'da TO'G'RIDAN-TO'G'RI ishga tushiriladi - chunki
# bir necha yashirin qatlam ichidan ko'tarilgan GUI ba'zan barqaror
# ishlamaydi (derman yopilib ketadi).

# Bot fon rejimida ishlaydi. To'xtasa (yoki xato bersa) qayta ko'tarilmaydi -
# har bootda faqat bitta nusxa ishga tushadi. Qayta ishga tushirish kerak bo'lsa:
# scripts\run_bot.bat.
$botLog = Join-Path $root 'memory\bot.log'
$startedAt = Get-Date
& cmd /c ('"' + $python + '" "' + (Join-Path $root 'main.py') + '" >> "' + $outLog + '" 2>&1')
$exitCode = $LASTEXITCODE
Add-Content $outLog "----- main.py tugadi $(Get-Date) exit=$exitCode -----"

# Bot darhol yiqilsa sabab bot.log'da ANIQ ko'rinishi kerak: exit kod +
# stdout/stderr oxiri (traceback shu yerda bo'ladi).
if ($exitCode -ne 0) {
    Add-Content $botLog "===== BOT YIQILDI: exit=$exitCode | $($startedAt.ToString('yyyy-MM-dd HH:mm:ss')) ====="
    Add-Content $botLog "python: $python"
    Add-Content $botLog "buyruq: main.py (scripts\autostart_loop.ps1 orqali)"
    $tail = @()
    if (Test-Path $outLog) { $tail = Get-Content $outLog -Tail 40 }
    if ($tail.Count -gt 0) {
        Add-Content $botLog "----- xato chiqishi (memory\bot_stdout.log oxiri) -----"
        $tail | Add-Content $botLog
    }
    Add-Content $botLog "===== BOT YIQILDI yozuvi tugadi ====="
}
