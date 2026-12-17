; Reconix 3.2.0
; Build with installer\build_setup.ps1. The staged files are in dist\stage.

#define AppVersion "3.2.0"
#define AppName "Reconix"
#define AppExe "aryabhangy_compare.exe"

[Setup]
AppId={{C4E8A1B2-7D35-4F19-9A60-1B2E8C7D4A91}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Arya Bhangy Motors
DefaultDirName={autopf}\Reconix
DefaultGroupName=Reconix
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=Reconix-Setup-{#AppVersion}
SetupIconFile=..\flutter_app\windows\runner\resources\app_icon.ico
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName} {#AppVersion}
VersionInfoVersion={#AppVersion}
VersionInfoProductVersion={#AppVersion}
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Files]
Source: "..\dist\stage\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"; Flags: checkedonce

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Open {#AppName}"; Flags: nowait postinstall skipifsilent

[Code]
var
  DeleteSavedData: Boolean;
  KeepRadio: TNewRadioButton;
  DeleteRadio: TNewRadioButton;

procedure SelectKeep(Sender: TObject);
begin
  KeepRadio.Checked := True;
end;

procedure SelectDelete(Sender: TObject);
begin
  DeleteRadio.Checked := True;
end;

function SavedDataDir: String;
begin
  Result := ExpandConstant('{userappdata}\AryabhangyCompare');
end;

function AskSavedData: Boolean;
var
  Form: TSetupForm;
  Lead, KeepDetail, DeleteDetail: TNewStaticText;
  UninstallButton, CancelButton: TNewButton;
  Margin, ButtonWidth: Integer;
begin
  DeleteSavedData := False;
  Form := CreateCustomForm(440, 236, True, True);
  try
    Form.BorderStyle := bsDialog;
    Form.Caption := 'Reconix Uninstall';

    Margin := ScaleX(16);

    Lead := TNewStaticText.Create(Form);
    Lead.Parent := Form;
    Lead.Caption := 'The program will be removed.';
    Lead.Left := Margin;
    Lead.Top := ScaleY(18);
    Lead.AutoSize := True;

    KeepRadio := TNewRadioButton.Create(Form);
    KeepRadio.Parent := Form;
    KeepRadio.Caption := 'Keep the data';
    KeepRadio.Left := Margin;
    KeepRadio.Top := ScaleY(52);
    KeepRadio.Width := Form.ClientWidth - (Margin * 2);
    KeepRadio.Height := ScaleY(18);
    KeepRadio.Checked := True;

    KeepDetail := TNewStaticText.Create(Form);
    KeepDetail.Parent := Form;
    KeepDetail.Caption := 'Settings and compare history stay on this PC.';
    KeepDetail.Left := Margin + ScaleX(20);
    KeepDetail.Top := ScaleY(74);
    KeepDetail.Width := Form.ClientWidth - KeepDetail.Left - Margin;
    KeepDetail.Height := ScaleY(32);
    KeepDetail.WordWrap := True;
    KeepDetail.AutoSize := False;
    KeepDetail.Font.Color := $005C5C5C;
    KeepDetail.OnClick := @SelectKeep;

    DeleteRadio := TNewRadioButton.Create(Form);
    DeleteRadio.Parent := Form;
    DeleteRadio.Caption := 'Delete the data';
    DeleteRadio.Left := Margin;
    DeleteRadio.Top := ScaleY(118);
    DeleteRadio.Width := Form.ClientWidth - (Margin * 2);
    DeleteRadio.Height := ScaleY(18);

    DeleteDetail := TNewStaticText.Create(Form);
    DeleteDetail.Parent := Form;
    DeleteDetail.Caption := 'Settings and compare history are permanently deleted.';
    DeleteDetail.Left := KeepDetail.Left;
    DeleteDetail.Top := ScaleY(140);
    DeleteDetail.Width := Form.ClientWidth - DeleteDetail.Left - Margin;
    DeleteDetail.Height := ScaleY(32);
    DeleteDetail.WordWrap := True;
    DeleteDetail.AutoSize := False;
    DeleteDetail.Font.Color := $005C5C5C;
    DeleteDetail.OnClick := @SelectDelete;

    UninstallButton := TNewButton.Create(Form);
    UninstallButton.Parent := Form;
    UninstallButton.Caption := 'Uninstall';
    UninstallButton.ModalResult := mrOk;
    UninstallButton.Default := True;
    UninstallButton.Height := ScaleY(26);

    CancelButton := TNewButton.Create(Form);
    CancelButton.Parent := Form;
    CancelButton.Caption := 'Cancel';
    CancelButton.ModalResult := mrCancel;
    CancelButton.Cancel := True;
    CancelButton.Height := ScaleY(26);

    ButtonWidth := Form.CalculateButtonWidth([UninstallButton.Caption, CancelButton.Caption]);
    CancelButton.Width := ButtonWidth;
    UninstallButton.Width := ButtonWidth;
    CancelButton.Left := Form.ClientWidth - Margin - ButtonWidth;
    CancelButton.Top := ScaleY(190);
    UninstallButton.Left := CancelButton.Left - ScaleX(8) - ButtonWidth;
    UninstallButton.Top := CancelButton.Top;

    Form.ActiveControl := UninstallButton;

    Result := Form.ShowModal = mrOk;
    if Result then
      DeleteSavedData := DeleteRadio.Checked;
  finally
    Form.Free;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    { A silent uninstall keeps the data. }
    if UninstallSilent then
      DeleteSavedData := False
    else if not AskSavedData then
      Abort;
  end
  else if (CurUninstallStep = usPostUninstall) and DeleteSavedData then
  begin
    DataDir := SavedDataDir;
    if (DataDir <> '') and (CompareText(ExtractFileName(DataDir), 'AryabhangyCompare') = 0) and DirExists(DataDir) then
      DelTree(DataDir, True, True, True);
  end;
end;
