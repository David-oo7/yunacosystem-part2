# "Kirishda ishga tushir" vazifasini o'chiradi.
$ErrorActionPreference = "Stop"
$task = Get-ScheduledTask -TaskName "YunaLaptopAgent" -ErrorAction SilentlyContinue
if ($null -eq $task) {
    Write-Host "Vazifa topilmadi."
    exit 0
}
Unregister-ScheduledTask -TaskName "YunaLaptopAgent" -Confirm:$false
Write-Host "Tayyor: 'YunaLaptopAgent' vazifasi o'chirildi."
