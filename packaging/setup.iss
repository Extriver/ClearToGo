; ClearToGo setup wizard (operator 2026-12-09: "a proper setup"): ClearToGo-Setup.exe.
;
; Pages: Welcome -> Shortcuts -> Ready -> Installing -> License key -> Finish (Launch ClearToGo).
; It wraps Velopack's installer (ClearToGo-win-Setup.exe, run silently), so the program is installed exactly as before:
; %LOCALAPPDATA%\ClearToGo, no administrator rights, automatic updates, uninstall in Windows Settings > Apps (Velopack).
; This wizard itself leaves nothing behind (Uninstallable=no). The license key is checked by the installed program
; (ClearToGo.exe --setup-info / --setup-activate, cleartogo/setup_steps.py) - same checks as the license window.
;
; Built by packaging/build.ps1 -Pack:  ISCC /DMyVersion=1.0.n packaging\setup.iss
; No operator data in this file (it ships to every customer).

#ifndef MyVersion
  #define MyVersion "1.0.0"
#endif
#ifndef VeloSetup
  #define VeloSetup "..\build\releases\ClearToGo-win-Setup.exe"
#endif
#define Img "..\build\setup\"

[Setup]
AppId=ClearToGo
AppName=ClearToGo
AppVersion={#MyVersion}
AppVerName=ClearToGo {#MyVersion}
AppPublisher=ClearToGo
VersionInfoVersion={#MyVersion}
VersionInfoDescription=ClearToGo Setup
WizardStyle=modern
WizardSizePercent=110
WizardImageFile={#Img}wizard.bmp,{#Img}wizard-125.bmp,{#Img}wizard-150.bmp,{#Img}wizard-175.bmp,{#Img}wizard-200.bmp,{#Img}wizard-250.bmp
WizardSmallImageFile={#Img}small.bmp,{#Img}small-125.bmp,{#Img}small-150.bmp,{#Img}small-175.bmp,{#Img}small-200.bmp,{#Img}small-250.bmp
SetupIconFile=..\cleartogo\resources\app.ico
PrivilegesRequired=lowest
CreateAppDir=no
DisableProgramGroupPage=yes
DisableWelcomePage=no
LicenseFile=EULA.txt
Uninstallable=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\build\releases
OutputBaseFilename=ClearToGo-Setup
Compression=lzma2
SolidCompression=yes

[Messages]
WelcomeLabel2=This will install [name/ver] on your computer.%n%nClearToGo is installed for your Windows user (no administrator rights needed) and keeps itself up to date.%n%nYour data is kept separately and is never removed by updates.%n%nIt is recommended that you close ClearToGo before continuing.
FinishedHeadingLabel=ClearToGo is installed
FinishedLabelNoIcons=ClearToGo has been installed on your computer. It is in the Start menu, and it can be removed in Windows Settings > Apps.
FinishedLabel=ClearToGo has been installed on your computer. It is in the Start menu, and it can be removed in Windows Settings > Apps.

[Tasks]
Name: desktopicon; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts (a Start menu shortcut is always created):"

[Files]
Source: "{#VeloSetup}"; Flags: dontcopy

[Run]
Filename: "{localappdata}\ClearToGo\ClearToGo.exe"; Description: "Launch ClearToGo"; Flags: postinstall nowait skipifsilent

[Code]
function SetEnvironmentVariable(lpName: String; lpValue: String): BOOL;
  external 'SetEnvironmentVariableW@kernel32.dll stdcall';

var
  KeyPage: TWizardPage;
  CodeEdit: TNewEdit;
  KeyMemo: TNewMemo;
  LaterCheck: TNewCheckBox;
  StateLabel: TNewStaticText;
  Licensed: Boolean;

function AppExe: String;
begin
  Result := ExpandConstant('{localappdata}\ClearToGo\current\ClearToGo.exe');
end;

{ Runs one setup step of the installed program; the answer lines are returned in Lines. }
function RunStep(const Params, OutFile: String; var Lines: TArrayOfString): Boolean;
var
  Code: Integer;
begin
  DeleteFile(OutFile);
  Result := Exec(AppExe, Params, '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0)
            and LoadStringsFromFile(OutFile, Lines) and (GetArrayLength(Lines) > 0);
  DeleteFile(OutFile);
  if Result and (Length(Lines[0]) > 0) and (Ord(Lines[0][1]) = $FEFF) then
    Lines[0] := Copy(Lines[0], 2, Length(Lines[0]) - 1);
end;

function Rest(const Lines: TArrayOfString; First: Integer): String;
var
  I: Integer;
begin
  Result := '';
  for I := First to GetArrayLength(Lines) - 1 do
    if Trim(Lines[I]) <> '' then
      Result := Trim(Result + ' ' + Lines[I]);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
  Started: Boolean;
  Progress: TOutputMarqueeProgressWizardPage;
begin
  Result := '';
  Progress := CreateOutputMarqueeProgressPage('Installing ClearToGo', 'Please wait while ClearToGo is installed.');
  Progress.Show;
  try
    Progress.Animate;
    ExtractTemporaryFile('ClearToGo-win-Setup.exe');
    { Velopack starts the program after installing it: CLEARTOGO_FROM_SETUP=1 makes it close at once
      (cleartogo/setup_steps.py; not '-- args': Velopack 1.2.161 crashes on them). Cleared again below, so the license
      step and 'Launch ClearToGo' start it normally. }
    SetEnvironmentVariable('CLEARTOGO_FROM_SETUP', '1');
    try
      Started := Exec(ExpandConstant('{tmp}\ClearToGo-win-Setup.exe'), '--silent', '', SW_SHOW, ewWaitUntilTerminated, Code);
    finally
      SetEnvironmentVariable('CLEARTOGO_FROM_SETUP', '');
    end;
    if not Started then
      Result := 'The ClearToGo installer could not be started: ' + SysErrorMessage(Code)
    else if (Code <> 0) or not FileExists(AppExe) then
      Result := 'ClearToGo could not be installed (error ' + IntToStr(Code) + '). Close ClearToGo if it is open and run the setup again.';
  finally
    Progress.Hide;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  { Velopack always creates a desktop shortcut. }
  if (CurStep = ssPostInstall) and not WizardIsTaskSelected('desktopicon') then
    DeleteFile(ExpandConstant('{userdesktop}\ClearToGo.lnk'));
end;

procedure LaterClicked(Sender: TObject);
begin
  KeyMemo.Enabled := not LaterCheck.Checked;
end;

procedure InitializeWizard;
var
  L: TNewStaticText;
  Top: Integer;
begin
  KeyPage := CreateCustomPage(wpInfoAfter, 'License key', 'Activate ClearToGo on this computer.');

  L := TNewStaticText.Create(KeyPage);
  L.Parent := KeyPage.Surface;
  L.WordWrap := True;
  L.Width := KeyPage.SurfaceWidth;
  L.Caption := 'Computer code - send it to your ClearToGo supplier to receive a license key for this computer:';
  Top := L.Top + L.Height + ScaleY(6);

  CodeEdit := TNewEdit.Create(KeyPage);
  CodeEdit.Parent := KeyPage.Surface;
  CodeEdit.Top := Top;
  CodeEdit.Width := KeyPage.SurfaceWidth;
  CodeEdit.ReadOnly := True;
  Top := CodeEdit.Top + CodeEdit.Height + ScaleY(14);

  L := TNewStaticText.Create(KeyPage);
  L.Parent := KeyPage.Surface;
  L.Top := Top;
  L.Caption := 'License key:';
  Top := L.Top + L.Height + ScaleY(6);

  KeyMemo := TNewMemo.Create(KeyPage);
  KeyMemo.Parent := KeyPage.Surface;
  KeyMemo.Top := Top;
  KeyMemo.Width := KeyPage.SurfaceWidth;
  KeyMemo.Height := ScaleY(70);
  KeyMemo.ScrollBars := ssVertical;
  KeyMemo.WantReturns := False;
  Top := KeyMemo.Top + KeyMemo.Height + ScaleY(10);

  LaterCheck := TNewCheckBox.Create(KeyPage);
  LaterCheck.Parent := KeyPage.Surface;
  LaterCheck.Top := Top;
  LaterCheck.Width := KeyPage.SurfaceWidth;
  LaterCheck.Height := ScaleY(24);
  LaterCheck.Caption := 'Enter the license key later (ClearToGo asks for it when it starts)';
  LaterCheck.OnClick := @LaterClicked;
  Top := LaterCheck.Top + LaterCheck.Height + ScaleY(10);

  StateLabel := TNewStaticText.Create(KeyPage);
  StateLabel.Parent := KeyPage.Surface;
  StateLabel.Top := Top;
  StateLabel.Width := KeyPage.SurfaceWidth;
  StateLabel.WordWrap := True;
  StateLabel.Caption := '';
end;

procedure CurPageChanged(CurPageID: Integer);
var
  Lines: TArrayOfString;
begin
  if CurPageID = wpFinished then
    WizardForm.BackButton.Visible := False;  { the program is installed: nothing to go back to }
  if CurPageID <> KeyPage.ID then
    Exit;
  WizardForm.BackButton.Visible := False;  { already installed: nothing to go back to }
  if RunStep('--setup-info "' + ExpandConstant('{tmp}\info.txt') + '"', ExpandConstant('{tmp}\info.txt'), Lines) then
  begin
    CodeEdit.Text := Lines[0];
    Licensed := (GetArrayLength(Lines) > 1) and (Lines[1] = 'LICENSED');
    if Licensed then
    begin
      StateLabel.Font.Color := clGreen;
      StateLabel.Caption := 'A license key is already installed: ' + Rest(Lines, 2) + ' Paste a new key only to replace it.';
      LaterCheck.Caption := 'Keep the installed license key';
      LaterCheck.Checked := True;
      LaterClicked(nil);
    end;
  end
  else
    CodeEdit.Text := '(shown when ClearToGo starts)';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Lines: TArrayOfString;
  KeyFile: String;
begin
  Result := True;
  if (CurPageID <> KeyPage.ID) or LaterCheck.Checked then
    Exit;
  if Trim(KeyMemo.Text) = '' then
  begin
    MsgBox('Paste the license key you received, or tick "' + LaterCheck.Caption + '".', mbInformation, MB_OK);
    Result := False;
    Exit;
  end;
  { The key goes to the program in a file, never on its command line. }
  KeyFile := ExpandConstant('{tmp}\license-key.txt');
  SaveStringToFile(KeyFile, KeyMemo.Text, False);
  WizardForm.NextButton.Enabled := False;
  StateLabel.Font.Color := clWindowText;
  StateLabel.Caption := 'Checking the license key...';
  try
    Result := RunStep('--setup-activate "' + KeyFile + '" "' + ExpandConstant('{tmp}\activate.txt') + '"',
                      ExpandConstant('{tmp}\activate.txt'), Lines) and (Lines[0] = 'OK');
  finally
    DeleteFile(KeyFile);
    WizardForm.NextButton.Enabled := True;
  end;
  if Result then
  begin
    StateLabel.Font.Color := clGreen;
    StateLabel.Caption := 'Activated. ' + Rest(Lines, 1);
    MsgBox('ClearToGo is activated on this computer.' + #13#10#13#10 + Rest(Lines, 1), mbInformation, MB_OK);
  end
  else
  begin
    StateLabel.Font.Color := clRed;
    if GetArrayLength(Lines) > 1 then
      StateLabel.Caption := Rest(Lines, 1)
    else
      StateLabel.Caption := 'The license key could not be checked.';
    StateLabel.Caption := StateLabel.Caption + #13#10 + 'Correct the key, or tick "' + LaterCheck.Caption + '".';
  end;
end;
