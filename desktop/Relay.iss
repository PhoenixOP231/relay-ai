[Setup]
AppId=Relay.Local.Desktop
AppName=Relay
AppVersion=1.1.0
DefaultDirName={localappdata}\Programs\Relay
PrivilegesRequired=lowest
SetupArchitecture=x64
ArchitecturesAllowed=x64os
MinVersion=10.0.19041
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyPage=yes
DisableFinishedPage=yes
UsePreviousTasks=no
SetupIconFile=relay.ico
UninstallDisplayIcon={app}\.local\desktop\Relay.exe
OutputDir=..\dist
OutputBaseFilename=Relay-Setup-x64
Compression=zip/1
AppMutex=Local\Relay.Workspace.18766
RestartApplications=no

[Files]
Source: "..\.local\offline\webview.exe"; Flags: dontcopy nocompression
Source: "{#Stage}\*"; Excludes: "\.local\models\blobs\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
#ifndef Lite
Source: "{#Stage}\.local\models\blobs\*"; DestDir: "{app}\.local\models\blobs"; Flags: ignoreversion nocompression
#endif

[Icons]
Name: "{userdesktop}\Relay"; Filename: "{app}\.local\desktop\Relay.exe"; WorkingDir: "{app}"; Check: CreateLinks
Name: "{userprograms}\Relay"; Filename: "{app}\.local\desktop\Relay.exe"; WorkingDir: "{app}"; Check: CreateLinks

[Run]
Filename: "{app}\.local\desktop\Relay.exe"; WorkingDir: "{app}"; Flags: nowait skipifsilent

[Code]
function CreateLinks: Boolean;
begin
  Result := ExpandConstant('{param:SKIPLINKS|0}') <> '1';
end;

function HasRuntime(Root: Integer): Boolean;
var Version: String;
begin
  Result := RegQueryStringValue(Root,
    'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Version)
    and (Version <> '') and (Version <> '0.0.0.0');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var Code: Integer;
begin
  Result := '';
  if HasRuntime(HKLM32) or HasRuntime(HKCU) then exit;
  ExtractTemporaryFile('webview.exe');
  if not Exec(ExpandConstant('{tmp}\webview.exe'), '/silent /install', '', SW_HIDE,
              ewWaitUntilTerminated, Code) or not (HasRuntime(HKLM32) or HasRuntime(HKCU)) then
    Result := 'Microsoft WebView2 installation failed. Check your internet connection or install WebView2 and retry. Windows returned ' + IntToStr(Code) + '.';
end;
