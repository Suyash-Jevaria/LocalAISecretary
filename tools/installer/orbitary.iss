; Orbitary-Setup.exe: one file, no questions. Built by tools\make_release.py with Inno Setup 7 (https://jrsoftware.org).
; A new PC gets Documents\Orbitary. An Orbitary that's already there is updated in place: ai, data, logs and
; everything else that isn't part of the program stays exactly as it is.
#ifndef Version
  #error Run tools\make_release.py
#endif

[Setup]
AppId={{6E0F3C51-9A0B-4B52-8C57-0B17A2C5D1E8}
AppName=Orbitary
AppVersion={#Version}
AppVerName=Orbitary {#Version}
AppPublisher=Orbitary
AppPublisherURL=https://github.com/Suyash-Jevaria/Orbitary
DefaultDirName={code:InstallFolder}
UsePreviousAppDir=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableFinishedPage=yes
CloseApplications=no
WizardStyle=modern dark
SetupIconFile={#Stage}\orbitary.ico
UninstallDisplayIcon={app}\orbitary.ico
OutputDir={#Out}
OutputBaseFilename=Orbitary-Setup
Compression=lzma2/max
SolidCompression=yes
VersionInfoVersion={#Version}

[Messages]
SetupWindowTitle=Orbitary
WizardInstalling=Setting up Orbitary
InstallingLabel=This takes about a minute. Orbitary opens by itself when it's done.

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autodesktop}\Orbitary"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\Orbitary.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\orbitary.ico"
Name: "{userprograms}\Orbitary"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\Orbitary.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\orbitary.ico"

[Run]
Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\Orbitary.pyw"""; WorkingDir: "{app}"; Flags: nowait skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\update"
Type: filesandordirs; Name: "{app}\demo-data"
Type: dirifempty; Name: "{app}"

[Code]
var
  Folder: String;

function Under(Path, Parent: String): Boolean;
begin
  Result := (Parent <> '') and (Pos(Lowercase(AddBackslash(Parent)), Lowercase(AddBackslash(Path))) = 1);
end;

{ An Orbitary that Install.bat put here (version 5.0): its desktop shortcut knows the folder. }
function Existing: String;
var
  Shell, Link: Variant;
  Name, Dir: String;
begin
  Result := '';
  Name := ExpandConstant('{autodesktop}\Orbitary.lnk');
  if not FileExists(Name) then
    exit;
  try
    Shell := CreateOleObject('WScript.Shell');
    Link := Shell.CreateShortcut(Name);
    Dir := RemoveBackslashUnlessRoot(Link.WorkingDirectory);
    if (Dir <> '') and FileExists(Dir + '\Orbitary.pyw') and FileExists(Dir + '\app\config.py') and not Under(Dir, GetEnv('TEMP')) then
      Result := Dir;
  except
  end;
end;

{ Where this installer put it before, if it's still there (it may have been moved or deleted). }
function Previous: String;
begin
  if not RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6E0F3C51-9A0B-4B52-8C57-0B17A2C5D1E8}_is1', 'InstallLocation', Result) then
    Result := '';
  Result := RemoveBackslashUnlessRoot(Result);
  if (Result <> '') and not FileExists(Result + '\Orbitary.pyw') then
    Result := '';
end;

{ Documents\Orbitary, unless OneDrive copies Documents: it would try to upload the AI model, up to 24 GB. }
function InstallFolder(Param: String): String;
var
  Docs: String;
begin
  if Folder = '' then begin
    Folder := Existing;
    if Folder = '' then
      Folder := Previous;
    if Folder = '' then begin
      Docs := ExpandConstant('{userdocs}');
      if Under(Docs, GetEnv('OneDrive')) or Under(Docs, GetEnv('OneDriveConsumer')) or Under(Docs, GetEnv('OneDriveCommercial')) or (Copy(Docs, 1, 2) = '\\') then
        Docs := GetEnv('USERPROFILE');
      Folder := Docs + '\Orbitary';
    end;
  end;
  Result := Folder;
end;

function Ask(Method, Path: String): String;
var
  Http: Variant;
begin
  Result := '';
  try
    Http := CreateOleObject('WinHttp.WinHttpRequest.5.1');
    Http.SetTimeouts(1000, 1000, 3000, 3000);
    Http.SetProxy(1);
    Http.Open(Method, 'http://127.0.0.1:8195' + Path, False);
    Http.SetRequestHeader('Content-Type', 'application/json');
    if Method = 'POST' then
      Http.Send('{}')
    else
      Http.Send;
    Result := Http.ResponseText;
  except
  end;
end;

function Running: Boolean;
begin
  Result := Pos('orbitary', Ask('GET', '/api/ping')) > 0;
end;

function CloseOrbitary: Boolean;
var
  I: Integer;
begin
  Result := True;
  if not Running then
    exit;
  if SuppressibleMsgBox('Orbitary is open and has to close first. Close it now?' + #13#10 + 'Your chats, settings and downloads are kept.', mbConfirmation, MB_OKCANCEL, IDOK) <> IDOK then begin
    Result := False;
    exit;
  end;
  Ask('POST', '/api/quit');
  for I := 1 to 60 do begin
    Sleep(1000);
    if not Running then begin
      Sleep(4000);
      exit;
    end;
  end;
  Result := False;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not CloseOrbitary then
    Result := 'Orbitary is still open. Close it, then open this file again.';
end;

function InitializeUninstall: Boolean;
begin
  Result := CloseOrbitary;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if (Step = usPostUninstall) and not UninstallSilent and DirExists(ExpandConstant('{app}')) then
    if MsgBox('Also delete the AI, your chats and your settings?' + #13#10 + #13#10 + 'No keeps them in ' + ExpandConstant('{app}') + ', for when you install Orbitary again.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then begin
      DelTree(ExpandConstant('{app}\ai'), True, True, True);
      DelTree(ExpandConstant('{app}\data'), True, True, True);
      DelTree(ExpandConstant('{app}\logs'), True, True, True);
      RemoveDir(ExpandConstant('{app}'));
    end;
end;
