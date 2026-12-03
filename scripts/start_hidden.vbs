' Yuna - bot (main.py) va kampanionni (companion.py) konsol oynasisiz ishga tushiradi.
' HKCU\...\Run yozuvi shu faylni chaqiradi (administrator huquqi kerak emas).
Dim fso, shell, here, proj, bat
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

here = fso.GetParentFolderName(WScript.ScriptFullName)   ' ...\<loyiha>\scripts
proj = fso.GetParentFolderName(here)                     ' ...\<loyiha>
bat = fso.BuildPath(here, "autostart_all.bat")

If fso.FileExists(bat) Then
    shell.CurrentDirectory = proj
    ' 0 = oyna yashirin, False = tugashini kutmasdan qaytadi
    shell.Run "cmd /c """ & bat & """", 0, False
End If
