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
Source: "install_transaction.py"; Flags: dontcopy
Source: "install_transaction.py"; DestDir: "{app}\installer-support"; Flags: ignoreversion
; The app code and the embeddable Python. Reinstalling replaces these.
Source: "{#Staging}\app\*"; DestDir: "{app}\app"; Excludes: "cluster.json,conversations.jsonl"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Staging}\app\conversations.jsonl"; DestDir: "{app}\app"; Flags: onlyifdoesntexist uninsneveruninstall
Source: "{#Staging}\python\*"; DestDir: "{app}\python"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Staging}\browsers\*"; DestDir: "{app}\browsers"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Staging}\Grove.cmd"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Staging}\Grove (low power).cmd"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Staging}\Grove doctor.cmd"; DestDir: "{app}"; Flags: ignoreversion
; The owner's settings: installed only when missing, and never removed by uninstall.
; The app reads settings.json from its own folder (app\), so that is where it goes.
Source: "{#Staging}\settings.json"; DestDir: "{app}\app"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{group}\Grove"; Filename: "{app}\Grove.cmd"; WorkingDir: "{app}"
; Same app, conservative defaults: one inference thread, idle model release and
; no background autonomy jobs. See docs/LOW_POWER.md.
Name: "{group}\Grove (low power)"; Filename: "{app}\Grove (low power).cmd"; WorkingDir: "{app}"
Name: "{group}\Grove app"; Filename: "{app}\Grove app.cmd"; WorkingDir: "{app}"
Name: "{group}\Grove doctor"; Filename: "{app}\Grove doctor.cmd"; WorkingDir: "{app}"
Name: "{group}\Uninstall Grove"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\Grove.cmd"; Description: "Start Grove"; Flags: postinstall nowait skipifsilent unchecked

[Code]
var
  SnapshotPath, InstallLog: String;
  SnapshotReady, InstallComplete: Boolean;

function RunLogged(ProgramPath, Arguments: String): Boolean;
var
  ExitCode: Integer;
begin
  Log('Running: ' + ProgramPath + ' ' + Arguments);
  Result := Exec(ExpandConstant('{cmd}'), '/D /S /C ""' + ProgramPath + '" ' +
    Arguments + ' >> "' + InstallLog + '" 2>&1"', '', SW_HIDE,
    ewWaitUntilTerminated, ExitCode) and (ExitCode = 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  FreeBytes, TotalBytes: Int64;
  LogDir: String;
begin
  Result := '';
  LogDir := ExpandConstant('{localappdata}\Grove\install-logs');
  if not ForceDirectories(LogDir) then begin
    Result := 'Cannot create installer log directory: ' + LogDir;
    exit;
  end;
  InstallLog := LogDir + '\install-' + GetDateTimeString('yyyymmdd-hhnnss', '-', ':') + '.log';
  SaveStringToFile(InstallLog, 'Grove installer {#AppVersion}' + #13#10, False);
  if not GetSpaceOnDisk64(ExtractFileDrive(ExpandConstant('{app}')), FreeBytes, TotalBytes) or
     (FreeBytes < 4294967296) then begin
    Result := 'At least 4 GiB of free space is required. Log: ' + InstallLog;
    exit;
  end;
  if not ForceDirectories(ExpandConstant('{app}')) then begin
    Result := 'Installation directory is not writable. Log: ' + InstallLog;
    exit;
  end;
  ExtractTemporaryFile('install_transaction.py');
  if DirExists(ExpandConstant('{app}\app')) then begin
    if not FileExists(ExpandConstant('{app}\python\python.exe')) then begin
      Result := 'Existing app has no usable Python runtime. Back it up manually before reinstalling.';
      exit;
    end;
    SnapshotPath := ExpandConstant('{app}\.rollback\') + GetDateTimeString('yyyymmdd-hhnnss', '-', ':');
    if not RunLogged(ExpandConstant('{app}\python\python.exe'), '"' +
      ExpandConstant('{tmp}\install_transaction.py') + '" snapshot "' +
      ExpandConstant('{app}') + '" "' + SnapshotPath + '"') then begin
      Result := 'Backup failed; existing runtime was not replaced. Close Grove and check ' + InstallLog;
      exit;
    end;
    SnapshotReady := True;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then begin
    if not RunLogged(ExpandConstant('{app}\python\python.exe'), '"' +
      ExpandConstant('{app}\app\research_runtime_setup.py') + '"') then
      RaiseException('Installed OCR/browser readiness failed. See ' + InstallLog);
    InstallComplete := True;
    SaveStringToFile(InstallLog, 'Installation verified; rollback snapshot retained at ' + SnapshotPath + #13#10, True);
  end;
end;

procedure DeinitializeSetup();
begin
  if SnapshotReady and not InstallComplete then begin
    if not RunLogged(SnapshotPath + '\python\python.exe', '"' +
      ExpandConstant('{tmp}\install_transaction.py') + '" restore "' +
      ExpandConstant('{app}') + '" "' + SnapshotPath + '"') then begin
      Log('AUTOMATIC RESTORE FAILED. Preserve snapshot: ' + SnapshotPath);
      if not WizardSilent then MsgBox('Restore failed. Your backup is retained at ' + SnapshotPath +
        '. See ' + InstallLog, mbError, MB_OK);
    end;
  end;
end;
