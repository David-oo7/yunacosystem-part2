' AI Bot Agent - botni HECH QANDAY oyna ko'rsatmasdan fonga ishga tushiradi.
' Startup papkasidagi qisqa yolnoma shu faylni chaqiradi.
' (Ikkinchi nusxa xavfi yo'q: autostart_loop.ps1 ichida mutex himoyasi bor.)
' Bu .vbs scripts/ ichida - shu papkadagi autostart_all.bat'ni yashirin chaqiradi.
Set fso = CreateObject("Scripting.FileSystemObject")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
Set sh = CreateObject("WScript.Shell")
sh.Run """" & dir & "\autostart_all.bat""", 0, False
