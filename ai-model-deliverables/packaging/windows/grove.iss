; Inno Setup 6 script for Grove. Build with build-windows.ps1 (passes AppVersion and Staging).
; Per-user install: no administrator rights needed.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Staging
  #define Staging "staging"
#endif

[Setup]
AppName=Grove
AppVersion={#AppVersion}
AppPublisher=Grove
DefaultDirName={localappdata}\Programs\Grove
DefaultGroupName=Grove
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=dist
OutputBaseFilename=GroveSetup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
UninstallDisplayName=Grove {#AppVersion}

[Files]
; The app code and the embeddable Python. Reinstalling replaces these.
Source: "{#Staging}\app\*"; DestDir: "{app}\app"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Staging}\python\*"; DestDir: "{app}\python"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Staging}\Grove.cmd"; DestDir: "{app}"; Flags: ignoreversion
; The owner's settings: installed only when missing, and never removed by uninstall.
; The app reads settings.json from its own folder (app\), so that is where it goes.
Source: "{#Staging}\settings.json"; DestDir: "{app}\app"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{group}\Grove"; Filename: "{app}\Grove.cmd"; WorkingDir: "{app}"
Name: "{group}\Uninstall Grove"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\Grove.cmd"; Description: "Start Grove"; Flags: postinstall nowait skipifsilent unchecked
