@echo off
REM Avtomatik ishga tushirishni bekor qiladi (ikkala Task Scheduler vazifasini o'chiradi).
schtasks /delete /tn "AI_Bot_Agent_Startup"   /f 2>nul && echo AI_Bot_Agent_Startup   o'chirildi. || echo AI_Bot_Agent_Startup   topilmadi.
schtasks /delete /tn "AI_Bot_Agent_Autostart" /f 2>nul && echo AI_Bot_Agent_Autostart o'chirildi. || echo AI_Bot_Agent_Autostart topilmadi.
REM Administratorsiz o'rnatilgan variant (HKCU Run yozuvi).
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v YunaAutostart /f 2>nul && echo YunaAutostart (Run) o'chirildi. || echo YunaAutostart (Run) topilmadi.
echo Bekor qilindi.
pause
