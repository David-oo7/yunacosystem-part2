# ============================================================
# AI Bot Agent - "uyg'onish" (wake) vazifasi boshqaruvi.
#
# Task Scheduler'da WakeToRun (kompyuterni uyqu/hibernate'dan
# uyg'otadigan) vazifani yaratadi, o'chiradi yoki holatini
# qaytaradi. Python tomoni (tools/power_ops.py) shu skriptni
# -File rejimida chaqiradi, ya'ni ikki tomonlama kvotka
# (escaping) muammosi yo'q.
#
# Chiqindi formati (har bir qator bir maydon, Python oson o'qiydi):
#   OK|state=Ready|wake=True|wakeXml=True|next=07.10.2026 07:30|kind=DAILY
#   MISSING
#   ERROR|<matn>
# ============================================================

param(
    [Parameter(Mandatory = $true)][ValidateSet('apply', 'remove', 'status', 'hardware')][string]$Action,
    [string]$TaskName = 'AI_Bot_Agent_Wake',
    [string]$Time = '',
    [ValidateSet('daily', 'once')][string]$Mode = 'daily',
    [string]$BatPath = ''
)

$ErrorActionPreference = 'Stop'
$OutputEncoding = [System.Text.Encoding]::UTF8

function Write-Line([string]$text) {
    [Console]::Out.WriteLine($text)
}

try {
    if ($Action -eq 'hardware') {
        # Apparat darajasidagi uyg'onish imkonlari. Python inline PS qilmaydi
        # (tashqi qabiq $-belgilarni yo'qotishi mumkin).
        # Diqqat: bu tizimda console kodlagichi kirill harflarini '?' qilib
        # yuboradi, shuning uchun powercfg MATNIGA emas, faqat ASCII belgilarga
        # (PS/2, HID, S0) va funksional sinovlarga tayanamiz.
        $adapters = (Get-NetAdapter -Physical -ErrorAction SilentlyContinue |
            ForEach-Object { $_.InterfaceDescription }) -join ', '
        $armed = ((powercfg /devicequery wake_armed) -join ' ')
        $kb = [bool]($armed -match 'PS/2|HID|USB|Keyboard|Mouse')
        $modern = [bool](((powercfg /a) -join ' ') -match 'S0')
        # Win32_ComputerSystem.HibernationAvailable bu OS build'da bo'sh
        # qaytadi, shuning uchun reestr belgisiga qaraymiz (1 = hibernate yoqilgan).
        $powerKey = 'HKLM:\SYSTEM\CurrentControlSet\Control\Power'
        $hiberDefault = (Get-ItemProperty $powerKey -ErrorAction SilentlyContinue).HibernateEnabledDefault
        $hiber = [bool]($hiberDefault -ne 0)

        # WoL funksional sinovi: adapterni uyg'onishga ruxsat ro'yxatiga
        # qo'shish mumkinmi? Mumkin bo'lsa - WoL apparat darajasida bor.
        # Diqqat: powercfg xato holida stderr yozadi, $ErrorActionPreference
        # 'Stop' bo'lsa bu bizning skriptni uzib qo'yadi - shu oraliqda
        # 'Continue' ga qaytaramiz.
        $wol = $false
        $nic = (Get-NetAdapter -ErrorAction SilentlyContinue |
            Where-Object { $_.PhysicalMediaTypes -match '802\.' } |
            Select-Object -First 1)
        if (-not $nic) { $nic = Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Select-Object -First 1 }
        if ($nic) {
            $saved = $ErrorActionPreference
            $ErrorActionPreference = 'Continue'
            $probe = & powercfg /deviceenablewake $nic.InterfaceDescription 2>&1
            $wol = ($LASTEXITCODE -eq 0)
            $ErrorActionPreference = $saved
        }

        Write-Line ('OK|adapters=' + ($adapters -replace '\|', ';') +
            '|wol=' + $wol + '|kbmouse=' + $kb + '|modernStandby=' + $modern +
            '|hibernate=' + $hiber + '|nic=' + ($nic.InterfaceDescription -replace '\|', ';'))
        return
    }

    if ($Action -eq 'remove') {
        if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        }
        Write-Line "OK|removed=$TaskName"
        return
    }

    if ($Action -eq 'apply') {
        if (-not $Time) { throw 'Time parametrlari kerak (yyyy-MM-dd HH:mm)' }
        if (-not $BatPath) { throw 'BatPath parametrlari kerak' }
        if (-not (Test-Path -LiteralPath $BatPath)) { throw "Bat fayl topilmadi: $BatPath" }

        $when = [datetime]::ParseExact($Time, 'yyyy-MM-dd HH:mm', $null)
        $trigger = if ($Mode -eq 'once') {
            New-ScheduledTaskTrigger -Once -At $when
        } else {
            New-ScheduledTaskTrigger -Daily -At $when
        }
        $settings = New-ScheduledTaskSettingsSet `
            -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries `
            -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero)
        $taskAction = New-ScheduledTaskAction -Execute 'cmd.exe' `
            -Argument ('/c "' + $BatPath + '"')

        $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
        if ($existing) {
            Set-ScheduledTask -TaskName $TaskName -Action $taskAction `
                -Trigger $trigger -Settings $settings -Force | Out-Null
        } else {
            Register-ScheduledTask -TaskName $TaskName -Action $taskAction `
                -Trigger $trigger -Settings $settings -Force | Out-Null
        }
        Write-Line "OK|applied=$TaskName|$Mode|$Time"
        $Action = 'status'
    }

    # ---- status (apply dan keyin ham shu yerdan davom etadi) ----
    $task = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if (-not $task) {
        Write-Line 'MISSING'
        return
    }
    $info = Get-ScheduledTaskInfo -TaskName $TaskName
    $next = if ($info.NextRunTime) { $info.NextRunTime.ToString('dd.MM.yyyy HH:mm') } else { '-' }

    # Trigger tavsifi: kunlik/oddiy + boshlanish vaqti
    $start = ''
    try {
        $exported = Export-ScheduledTask -TaskName $TaskName
        if ($exported -match '<ScheduleByDay>') { $kind = 'DAILY' } else { $kind = 'ONCE' }
        # -Once va -Daily da boshlanish vaqti StartBoundary ichida yoziladi
        if ($exported -match '<StartBoundary>([^<]+)</StartBoundary>') {
            $start = ([datetime]$Matches[1]).ToString('dd.MM.yyyy HH:mm')
        } elseif ($exported -match '<StartTime>([^<]+)</StartTime>') {
            $start = $Matches[1]
        }
        # Muhim belgi: XML dagi WakeToRun (CIM property o'qilmaydi, lekin
        # hakikiy uyg'onish shu XML maydoniga qarab ishlaydi)
        $wakeXml = $exported -match '<WakeToRun>true</WakeToRun>'
    } catch {
        $kind = '?'
        $wakeXml = [bool]$task.Settings.WakeRequired
    }

    $last = if ($info.LastRunTime -and $info.LastRunTime.Year -gt 2000) {
        $info.LastRunTime.ToString('dd.MM.yyyy HH:mm')
    } else { 'hech qachon' }

    Write-Line ('OK|state=' + $task.State + '|wake=' + $wakeXml + '|next=' + $next +
        '|kind=' + $kind + '|start=' + $start + '|last=' + $last +
        '|result=' + $info.LastTaskResult + '|task=' + $TaskName)
}
catch {
    Write-Line ('ERROR|' + ($_.Exception.Message -replace '\|', ' '))
    exit 1
}
