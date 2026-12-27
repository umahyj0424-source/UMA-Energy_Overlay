[Setup]
AppId=UTL.EnergyOverlay
AppName=UTL Energy Overlay
AppVersion={#MyVersion}
VersionInfoVersion={#MyVersion}.0
DefaultDirName={localappdata}\Programs\UTL-Energy-Overlay
DefaultGroupName=UTL Energy Overlay
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
OutputBaseFilename=UTL-Energy-Overlay-{#MyVersion}-win-x64-Setup
Compression=lzma2
UninstallDisplayIcon={app}\UTL-Energy-Overlay.exe
WizardStyle=modern

[Files]
Source: "..\release\UTL-Energy-Overlay-{#MyVersion}-win-x64.exe"; DestDir: "{app}"; DestName: "UTL-Energy-Overlay.exe"; Flags: ignoreversion
Source: "..\build\vendor\ocr\notices\*"; DestDir: "{app}\notices"; Flags: recursesubdirs

[Icons]
Name: "{group}\UTL Energy Overlay"; Filename: "{app}\UTL-Energy-Overlay.exe"

[Run]
Filename: "{app}\UTL-Energy-Overlay.exe"; Description: "Start UTL Energy Overlay"; Flags: nowait postinstall skipifsilent
