; Wraps dist\szsdlc-ui-win95 (windows/szsdlc-ui-win95.spec) in a setup program
; for one person: no administrator rights, nothing outside their own folders.
;
;   iscc /DVersion=1.2.3 windows\installer.iss
;
; writes dist\szsdlc-ui-win95-setup-1.2.3.exe.

#ifndef Version
  #error Give the version: iscc /DVersion=1.2.3 windows\installer.iss
#endif
#define Name "szsdlc Viewer"
#define App "szsdlc-ui-win95"

[Setup]
; Never change AppId: it is how a new version finds the one it replaces.
AppId={{E9BE6E9C-65A3-4B71-9D2D-72B049A7C389}
AppName={#Name}
AppVersion={#Version}
AppVerName={#Name} {#Version}
AppPublisher=Stephen Zhao
AppPublisherURL=https://github.com/stephen-zhao/szsdlc-ui-win95
VersionInfoVersion={#Version}
PrivilegesRequired=lowest
; The bundled Python is 64-bit; Windows on Arm runs it too.
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={localappdata}\Programs\{#App}
DisableProgramGroupPage=yes
UninstallDisplayName={#Name}
UninstallDisplayIcon={app}\{#App}.exe
SetupIconFile=..\src\szsdlc_ui_win95\icon.ico
WizardStyle=modern
; The [Code] below stops the running copy itself.
CloseApplications=no
OutputDir=..\dist
OutputBaseFilename={#App}-setup-{#Version}
Compression=lzma2
SolidCompression=yes

; An upgrade starts from an empty program folder, so no file of the old version stays.
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\{#App}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\{#Name}"; Filename: "{app}\{#App}.exe"

[Run]
Filename: "{app}\{#App}.exe"; Description: "Start {#Name}"; Flags: nowait postinstall skipifsilent

; Nothing here removes %LOCALAPPDATA%\szsdlc-ui-win95 (its log) or
; anything of szsdlc's: uninstalling the viewer never touches a project.

[Code]
{ Stops the installed copy if it is running. False when it is still there afterwards. }
function StopRunning(): Boolean;
var
  Exe: String;
  Code: Integer;
begin
  Exe := ExpandConstant('{app}\{#App}.exe');
  Result := True;
  if not FileExists(Exe) then
    Exit;
  if not Exec(Exe, '--quit', '', SW_HIDE, ewWaitUntilTerminated, Code) then
    Log('Could not run --quit: ' + SysErrorMessage(Code))
  else
    Log(Format('--quit answered %d', [Code]));
  { Windows deletes a program only once it has ended, so this is also the proof
    that it has. It is about to be replaced or removed either way. }
  DelayDeleteFile(Exe, 40);
  Result := not FileExists(Exe);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not StopRunning() then
    Result := '{#Name} is still running. Quit it from its icon beside the clock, then try again.';
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usUninstall) and not StopRunning() then
  begin
    SuppressibleMsgBox('{#Name} is still running. Quit it from its icon beside the clock, then uninstall again.',
                       mbError, MB_OK, IDOK);
    Abort;
  end;
end;
