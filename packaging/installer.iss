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
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
[Files]
Source: "..\dist\Cutwillow\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{autoprograms}\Cutwillow"; Filename: "{app}\Cutwillow.exe"
Name: "{autodesktop}\Cutwillow"; Filename: "{app}\Cutwillow.exe"; Tasks: desktop
Name: "{usersendto}\Cutwillow"; Filename: "{app}\Cutwillow.exe"; Tasks: sendto
[Run]
Filename: "{app}\Cutwillow.exe"; Description: "Open Cutwillow"; Flags: nowait postinstall skipifsilent
[Code]
{ "Update now" in the app runs this installer without a window and asks it to open the app again. This also happens when installing
  didn't work, so that nobody is left without the app. }
procedure DeinitializeSetup();
var
  App: String;
  Code: Integer;
begin
  App := ExpandConstant('{param:REOPEN|}');
  if (App <> '') and WizardSilent() and FileExists(App) then
    Exec(App, '', ExtractFileDir(App), SW_SHOWNORMAL, ewNoWait, Code);
end;
