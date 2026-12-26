; Instalador do JustiEditor para Windows. Instala só para o usuário, sem pedir administrador.
; Peças, preferências, timbrado e chave da IA ficam em .justieditor, na pasta do usuário, e não são tocados.
; Montado por ferramentas/empacotar.py: /DVersao /DNumero /DOrigem /DSaida
[Setup]
AppId={{6E0B7C1D-93A4-4F5E-8D27-7A1C5B90E486}
AppName=JustiEditor
AppVersion={#Versao}
AppPublisher=RODSOFT
AppPublisherURL=https://rodsoft.com.br/produto/justieditor
AppSupportURL=https://rodsoft.com.br/suporte.php
DefaultDirName={localappdata}\Programs\JustiEditor
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir={#Saida}
OutputBaseFilename=JustiEditor-Windows-Setup
SetupIconFile=..\icones\justieditor.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
ChangesAssociations=yes
UninstallDisplayName=JustiEditor
UninstallDisplayIcon={app}\JustiEditor.exe
VersionInfoVersion={#Numero}
VersionInfoProductName=JustiEditor
VersionInfoCompany=RODSOFT

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "atalho"; Description: "Criar atalho na área de trabalho"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#Origem}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\JustiEditor"; Filename: "{app}\JustiEditor.exe"; WorkingDir: "{app}"; AppUserModelID: "Niehues.JustiEditor"
Name: "{autodesktop}\JustiEditor"; Filename: "{app}\JustiEditor.exe"; WorkingDir: "{app}"; AppUserModelID: "Niehues.JustiEditor"; Tasks: atalho

[Registry]
; Aparece em "Abrir com". O programa padrão quem escolhe é a pessoa.
Root: HKCU; Subkey: "Software\Classes\JustiEditor.Documento"; ValueType: string; ValueData: "Peça do JustiEditor"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\JustiEditor.Documento\DefaultIcon"; ValueType: string; ValueData: "{app}\JustiEditor.exe,0"
Root: HKCU; Subkey: "Software\Classes\JustiEditor.Documento\Application"; ValueType: string; ValueName: "ApplicationName"; ValueData: "JustiEditor"
Root: HKCU; Subkey: "Software\Classes\JustiEditor.Documento\Application"; ValueType: string; ValueName: "ApplicationIcon"; ValueData: "{app}\JustiEditor.exe,0"
Root: HKCU; Subkey: "Software\Classes\JustiEditor.Documento\Application"; ValueType: string; ValueName: "AppUserModelID"; ValueData: "Niehues.JustiEditor"
Root: HKCU; Subkey: "Software\Classes\JustiEditor.Documento\shell\open"; ValueType: string; ValueName: "FriendlyAppName"; ValueData: "JustiEditor"
Root: HKCU; Subkey: "Software\Classes\JustiEditor.Documento\shell\open\command"; ValueType: string; ValueData: """{app}\JustiEditor.exe"" ""%1"""
Root: HKCU; Subkey: "Software\Classes\.docx\OpenWithProgids"; ValueType: string; ValueName: "JustiEditor.Documento"; ValueData: ""; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\JustiEditor"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\JustiEditor\Capabilities"; ValueType: string; ValueName: "ApplicationName"; ValueData: "JustiEditor"
Root: HKCU; Subkey: "Software\JustiEditor\Capabilities"; ValueType: string; ValueName: "ApplicationDescription"; ValueData: "Editor de peças jurídicas"
Root: HKCU; Subkey: "Software\JustiEditor\Capabilities\FileAssociations"; ValueType: string; ValueName: ".docx"; ValueData: "JustiEditor.Documento"
Root: HKCU; Subkey: "Software\RegisteredApplications"; ValueType: string; ValueName: "JustiEditor"; ValueData: "Software\JustiEditor\Capabilities"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\JustiEditor.exe"; Description: "Abrir o JustiEditor"; Flags: nowait postinstall skipifsilent
Filename: "{app}\JustiEditor.exe"; Flags: nowait; Check: Reabrir

[Code]
function OpenProcess(Acesso: LongWord; Herda: Boolean; Pid: LongWord): THandle;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(H: THandle; Ms: LongWord): LongWord;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(H: THandle): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

function PidDoPrograma: Integer;
begin
  Result := StrToIntDef(ExpandConstant('{param:ESPERAR|0}'), 0);
end;

function Reabrir: Boolean;
begin
  Result := (PidDoPrograma > 0) and (ExpandConstant('{param:NAOABRIR|0}') = '0');
end;

{ Na atualização o próprio programa passa o seu número, e o instalador espera ele fechar. }
function InitializeSetup: Boolean;
var
  H: THandle;
begin
  Result := True;
  if PidDoPrograma > 0 then begin
    H := OpenProcess($00100000, False, PidDoPrograma);
    if H <> 0 then begin
      Result := WaitForSingleObject(H, 120000) = 0;
      CloseHandle(H);
      if not Result then
        SuppressibleMsgBox('O JustiEditor ainda está aberto. Feche o programa e tente de novo.', mbError, MB_OK, IDOK);
    end;
  end;
end;
