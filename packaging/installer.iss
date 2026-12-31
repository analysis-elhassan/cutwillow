; ISCC /DAppVersion=0.3.0 packaging\installer.iss   (after PyInstaller) -> dist\Cutwillow-Setup.exe
#ifndef AppVersion
  #error Pass /DAppVersion=x.y.z
#endif
[Setup]
AppId={{7B0F6E0B-51C7-4F0E-9B1B-5C0E8B7F2A64}
AppName=Cutwillow
AppVersion={#AppVersion}
AppPublisher=Cutwillow contributors
DefaultDirName={autopf}\Cutwillow
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
LicenseFile=..\LICENSE
InfoBeforeFile=..\PRIVACY.txt
SetupIconFile=..\assets\cutwillow.ico
UninstallDisplayIcon={app}\Cutwillow.exe
OutputDir=..\dist
OutputBaseFilename=Cutwillow-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; The helper behind the window has no window of its own, so asking it politely isn't enough.
CloseApplications=force
[Tasks]
Name: desktop; Description: "Add a desktop shortcut"
Name: sendto; Description: "Add Cutwillow to the right-click ""Send to"" menu for videos"
; Only the first time. After that the choice is kept in the app, under Help, and updating must not change it.
Name: newversions; Description: "Ask GitHub for the newest version number when Cutwillow opens"; Check: FirstInstall
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
[Files]
Source: "..\dist\Cutwillow\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{autoprograms}\Cutwillow"; Filename: "{app}\Cutwillow.exe"
Name: "{autodesktop}\Cutwillow"; Filename: "{app}\Cutwillow.exe"; Tasks: desktop
Name: "{usersendto}\Cutwillow"; Filename: "{app}\Cutwillow.exe"; Tasks: sendto
[Run]
Filename: "{app}\cutwillow-cli.exe"; Parameters: "updates off"; Flags: runhidden; Tasks: not newversions; Check: FirstInstall
Filename: "{app}\Cutwillow.exe"; Description: "Open Cutwillow"; Flags: nowait postinstall skipifsilent
[Code]
var
  First: Boolean;

function InitializeSetup: Boolean;
begin
  First := not RegKeyExists(HKA, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{7B0F6E0B-51C7-4F0E-9B1B-5C0E8B7F2A64}_is1');
  Result := True;
end;

function FirstInstall: Boolean;
begin
  Result := First;
end;
