; =============================================================
;  YUNA - bitta faylli o'rnatuvchi (Inno Setup 6)
;
;  Qurish:  powershell -File scripts\build_installer.ps1
;  Natija:  dist\Yuna_Setup_<versiya>.exe
;
;  MUHIM: o'rnatuvchi ichida .env (maxfiy kalitlar) YO'Q.
;  Har yangi laptopga o'rnatilganda scripts\setup_env.ps1 BO'SH kalitli
;  YANGI .env yaratadi (boshiga "# aelira-machine=<kompyuter nomi>" belgisi
;  qo'yadi) va oxirida "Kalitlarni sozlash" oynasi ochiladi - kalitlarni
;  laptop egasi o'zi kiritadi.
; =============================================================

#define MyAppName      "Yuna"
#define MyAppVersion   "1.0.0"
#define MyAppPublisher "Yuna"
#define MyAppExeName   "Yuna_Start.exe"

#ifndef ProjSource
  #define ProjSource "..\installer\stage\Yuna"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif

[Setup]
AppId={{AELIRA-DESKTOP-HUB-2026}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={sd}\Yuna
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
AllowNoIcons=yes
; Reja vazifalari (avtostart) uchun administrator kerak
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=Yuna_Setup_{#MyAppVersion}
SetupIconFile={#ProjSource}\resources\aelira.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
DisableWelcomePage=no

[Languages]
Name: "uz"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Ish stiga yorliq qo'yish"
Name: "autostart";  Description: "Kompyuter yoqilganda bot + kampanion avtomatik ishga tushsin (reja vazifalari)"
Name: "pip";        Description: "Python paketlarini o'rnatish (internet kerak, 5-15 daqiqa)"; GroupDescription: "O'rnatish qadamlari:"

[Files]
; Butun loyiha (stage papkadan - .git/.env/__pycache__ tashlab ketilgan)
Source: "{#ProjSource}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Dirs]
Name: "{app}\music"
Name: "{app}\memory"
Name: "{app}\memory\music_cache"

[Icons]
Name: "{group}\Yuna - Boshlash"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{group}\Yuna - To'xtatish"; Filename: "{app}\Yuna_Stop.exe"; WorkingDir: "{app}"
Name: "{group}\Yuna - Kalitlarni sozlash"; Filename: "{app}\scripts\key_setup.bat"; WorkingDir: "{app}"
Name: "{group}\Yuna - Qayta sozlash (pip/avtostart)"; Filename: "{app}\scripts\setup_env.bat"; Parameters: "-Autostart -Keys"; WorkingDir: "{app}"
Name: "{commondesktop}\Yuna"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
; 1) Python + paketlar + .env + reja vazifalari + ishga tushirish
Filename: "powershell.exe"; \
  Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\setup_env.ps1"" {code:SetupFlags}"; \
  StatusMsg: "Python va paketlar o'rnatilmoqda... (bir necha daqiqa)"; \
  Flags: runhidden waituntilterminated

; 2) Kalitlar oynasi - HAR DOIM ochiladi (bu laptopning .env'ida kalit yo'q,
;    egasi o'z kalitlarini kiritishi kerak)
Filename: "{app}\scripts\key_setup.bat"; Description: "Kalitlarni sozlash (.env)"; \
  StatusMsg: "Kalitlarni sozlash oynasi ochilmoqda..."; \
  Flags: skipifdoesntexist postinstall nowait

; 3) Birinchi ishga tushirish
Filename: "{app}\{#MyAppExeName}"; Description: "Yuna'ni ishga tushirish"; \
  Flags: postinstall skipifsilent nowait

[UninstallRun]
; O'rnatuvchi o'chirilsa reja vazifalari ham tozalanadi.
; RunOnceId - har bir qator uchun noyob identifikator (ISCC ogohlantirishi
; shu bo'lmaganida chiqadi: bir marta bajarilganini yodda tutish uchun).
Filename: "schtasks.exe"; Parameters: "/Delete /TN AI_Bot_Agent_Startup /F";  RunOnceId: "DelAeliraStartupTask";  Flags: runhidden
Filename: "schtasks.exe"; Parameters: "/Delete /TN AI_Bot_Agent_Autostart /F"; RunOnceId: "DelAeliraAutostartTask"; Flags: runhidden
Filename: "schtasks.exe"; Parameters: "/Delete /TN AI_Bot_Agent_Wake /F";      RunOnceId: "DelAeliraWakeTask";     Flags: runhidden
; Ishlayotgan bot/kampanion jarayonlarini ham to'xtatamiz (Stop exe o'zi
; kerakli tartibni bajaradi).
Filename: "{app}\Yuna_Stop.exe"; RunOnceId: "StopAeliraBeforeRemove"; Flags: runhidden skipifdoesntexist

[Code]
function SetupFlags(Param: String): String;
var
  s: String;
begin
  { setup_env.ps1 uchun qadamlar: -SkipPip / -Autostart / -Launch }
  s := '-Launch ';
  if not WizardIsTaskSelected('pip')       then s := s + '-SkipPip ';
  if WizardIsTaskSelected('autostart')     then s := s + '-Autostart ';
  Result := Trim(s);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    { Pascal stringsida apostrof ikkilantiriladi: o''rnatildi }
    Log('Yuna o''rnatildi: ' + ExpandConstant('{app}'));
  end;
end;

function InitializeUninstall(): Boolean;
begin
  Result := True;
  MsgBox('Diqqat: o''chirish reja vazifalarini ham o''lib tashlaydi. ' +
         'Maxfiy kalitlar (.env) o''chirilmaydi.', mbInformation, MB_OK);
end;
