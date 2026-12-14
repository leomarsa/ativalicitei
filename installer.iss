#define AppName "AtivaLICITEI"
#ifndef AppVersion
  #define AppVersion "3.6.1"
#endif
#define AppKey "{05E62D6C-2F9F-4F8A-8A83-9D3F1AE01B7B}"
#define AppExe "AtivaLICITEI.exe"

#if DirExists(SourcePath + "dist\AtivaLICITEI\_internal\pymupdf") || DirExists(SourcePath + "dist\AtivaLICITEI\_internal\fitz")
  #error "Distribuicao antiga com PyMuPDF. Gere novamente dist com build_exe.bat."
#endif

[Setup]
AppId={{#AppKey}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
UsePreviousAppDir=yes
UninstallDisplayIcon={app}\ativalicitei_instalador.ico
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
OutputDir=dist\installer
OutputBaseFilename=AtivaLICITEI-Setup-x64
SetupIconFile=assets\ativalicitei_instalador.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
AppMutex=AtivaLICITEI.App
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar ícone do AtivaLICITEI na Área de Trabalho"; GroupDescription: "Atalhos"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal\pymupdf"
Type: filesandordirs; Name: "{app}\_internal\fitz"
Type: filesandordirs; Name: "{app}\_internal\pymupdf-*.dist-info"

[Files]
Source: "assets\ativalicitei_instalador.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "dist\AtivaLICITEI\*"; DestDir: "{app}"; Excludes: "\data\*,\database\*,\backups\*,\exports\*,\logs\*,\documentos_radar\*,*.sqlite,*.sqlite3,*.sqlite3-wal,*.sqlite3-shm,*.db,*.db-wal,*.db-shm,.env,.env.*"; Flags: ignoreversion recursesubdirs createallsubdirs

[UninstallDelete]
Type: files; Name: "{app}\atualizado_em.txt"

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; IconFilename: "{app}\ativalicitei_instalador.ico"; IconIndex: 0
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; IconFilename: "{app}\ativalicitei_instalador.ico"; IconIndex: 0; Tasks: desktopicon

[Code]
const
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#AppKey}_is1';

var
  InstalledDir: String;
  InstalledVersion: String;

function ReadExistingInstall(Root: Integer): Boolean;
begin
  Result := RegQueryStringValue(Root, UninstallKey, 'InstallLocation', InstalledDir);
  if Result then
  begin
    InstalledDir := RemoveBackslashUnlessRoot(Trim(InstalledDir));
    Result := (InstalledDir <> '') and DirExists(InstalledDir);
    if Result then
      RegQueryStringValue(Root, UninstallKey, 'DisplayVersion', InstalledVersion);
  end;
end;

function InitializeSetup(): Boolean;
var
  OldVersion, NewVersion: Int64;
  Question: String;
begin
  Result := True;
  if not ReadExistingInstall(HKLM64) then
  begin
    InstalledDir := ExpandConstant('{autopf}\{#AppName}');
    if not FileExists(AddBackslash(InstalledDir) + '{#AppExe}') then
    begin
      InstalledDir := '';
      Exit;
    end;
  end;

  if StrToVersion(InstalledVersion, OldVersion) and StrToVersion('{#AppVersion}', NewVersion) then
  begin
    if ComparePackedVersion(OldVersion, NewVersion) > 0 then
    begin
      SuppressibleMsgBox(
        'A instalação existente (versão ' + InstalledVersion + ') é mais recente do que este Setup ({#AppVersion}).',
        mbError, MB_OK, IDOK);
      Result := False;
      Exit;
    end;
  end;

  if not WizardSilent then
  begin
    Question := 'Foi encontrada uma instalação do AtivaLICITEI em:' + #13#10 +
      InstalledDir + #13#10#13#10 +
      'Deseja atualizar os arquivos do programa nesta pasta?' + #13#10 +
      'O banco de dados e as configurações do usuário serão preservados.';
    Result := MsgBox(Question, mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
  end;
end;

procedure InitializeWizard();
begin
  if InstalledDir <> '' then
    WizardForm.DirEdit.Text := InstalledDir;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := (InstalledDir <> '') and (PageID = wpSelectDir);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if (InstalledDir <> '') and
     (CompareText(RemoveBackslashUnlessRoot(WizardDirValue), InstalledDir) <> 0) then
    Result := 'A atualização deve usar a pasta da instalação existente: ' + InstalledDir;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    if not SaveStringToFile(ExpandConstant('{app}\atualizado_em.txt'),
         GetDateTimeString('yyyy-mm-dd hh:nn:ss', '-', ':') + #13#10, False) then
      Log('Não foi possível registrar a data da atualização.');
end;
