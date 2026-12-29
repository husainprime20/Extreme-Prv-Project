; ExtremeAppPlayer - Inno Setup script (per-user install, no admin needed)
;
; Build:
;   1. pyinstaller ExtremeAppPlayer.spec --noconfirm
;   2. "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" packaging\windows\ExtremeAppPlayer.iss
; Output: Output\ExtremeAppPlayer-Setup.exe
;
; The setup only contains the launcher app. Android itself (~6 GB) is
; downloaded by ExtremeAppPlayer on first run from Google's servers.

#define MyAppName "ExtremeAppPlayer"
#define MyAppVersion "1.3.0"
#define MyAppPublisher "Extreme"
#define MyAppExeName "ExtremeAppPlayer.exe"

[Setup]
AppId={{8E7B4A1C-3F25-4D6E-9C41-3A77E9B204D1}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\ExtremeAppPlayer
DefaultGroupName=ExtremeAppPlayer
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\Output
OutputBaseFilename=ExtremeAppPlayer-Setup
SetupIconFile=..\..\assets\extreme.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Dirs]
Name: "{localappdata}\ExtremeAppPlayer"

[Files]
Source: "..\..\dist\ExtremeAppPlayer\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\ExtremeAppPlayer"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall ExtremeAppPlayer"; Filename: "{uninstallexe}"
Name: "{autodesktop}\ExtremeAppPlayer"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch ExtremeAppPlayer"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; App data (Android SDK/image/games) lives here - remove with the app only if empty-ish.
; We deliberately do NOT delete it silently: users may reinstall.
Name: "{localappdata}\ExtremeAppPlayer\logs"; Type: filesandordirs
