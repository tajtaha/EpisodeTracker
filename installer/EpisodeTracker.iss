; EpisodeTracker Windows installer recipe (Inno Setup 6)
; Build after PyInstaller (dist\EpisodeTracker\ must exist):
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\EpisodeTracker.iss
; Output: installer-out\EpisodeTracker-Setup-<version>.exe

#define MyAppName "EpisodeTracker"
#define MyAppVersion "1.1.2"
#define MyAppPublisher "tajtaha"
#define MyAppURL "https://github.com/tajtaha/EpisodeTracker"
#define MyAppExeName "EpisodeTracker.exe"

[Setup]
AppId={{6BFB2FC1-2FB3-4CEA-B9D9-691E67F4889E}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
AppComments=Windows 10/11 (64-bit) + PotPlayer only. Companion tracker, not a media player; no other player is supported. The Movies page is a manual watchlist.
VersionInfoVersion=1.1.2.0
VersionInfoDescription={#MyAppName} {#MyAppVersion} setup (Windows 10/11 + PotPlayer only)
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
InfoBeforeFile=before-install.txt
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\installer-out
OutputBaseFilename=EpisodeTracker-Setup-{#MyAppVersion}
SetupIconFile=..\episodetracker.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=force
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "startup"; Description: "Start {#MyAppName} when I sign in to Windows"; GroupDescription: "Startup options:"; Flags: unchecked

[Files]
Source: "..\dist\EpisodeTracker\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\_internal\episodetracker.ico"; AppUserModelID: "EpisodeTracker"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\_internal\episodetracker.ico"; AppUserModelID: "EpisodeTracker"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "EpisodeTracker"; ValueData: """{app}\{#MyAppExeName}"" --background"; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  command: string;
  appDir: string;
begin
  if CurUninstallStep = usUninstall then
  begin
    if RegQueryStringValue(HKEY_CURRENT_USER,
      'Software\Microsoft\Windows\CurrentVersion\Run',
      'EpisodeTracker', command) then
    begin
      appDir := ExpandConstant('{app}');
      if Pos(LowerCase(appDir), LowerCase(command)) > 0 then
        RegDeleteValue(HKEY_CURRENT_USER,
          'Software\Microsoft\Windows\CurrentVersion\Run', 'EpisodeTracker');
    end;
  end;
end;
