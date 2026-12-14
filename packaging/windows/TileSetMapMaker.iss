; SPDX-License-Identifier: GPL-2.0-or-later
; Copyright (C) 2026 Atom-66
; Inno Setup 6 installer script for TileSet Map Maker (Windows x86_64)
;
; Reuses the exact PyInstaller-built TileSetMapMaker.exe (including Rust Core,
; icons, translations, and license notices) without rebuilding the application.
;
; Required preprocessor defines passed by build.py / CI:
;   /DMyAppVersion=9.11.0
;   /DMySourceExe=...\dist\TileSetMapMaker.exe
;   /DMyDistributionJson=...\build\windows-installer\distribution.json
;   /DMyIconFile=...\build\windows-spec\TileSetMapMaker.ico
;   /DMyOutputDir=...\dist
;   /DMyOutputBaseFilename=TileSetMapMaker-9.11.0-Windows-x86_64-Setup

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif

#ifndef MySourceExe
  #define MySourceExe "..\..\dist\TileSetMapMaker.exe"
#endif

#ifndef MyDistributionJson
  #define MyDistributionJson "..\..\build\windows-installer\distribution.json"
#endif

#ifndef MyIconFile
  #define MyIconFile "..\..\build\windows-spec\TileSetMapMaker.ico"
#endif

#ifndef MyOutputDir
  #define MyOutputDir "..\..\dist"
#endif

#ifndef MyOutputBaseFilename
  #define MyOutputBaseFilename "TileSetMapMaker-" + MyAppVersion + "-Windows-x86_64-Setup"
#endif

#define MyAppName "TileSet Map Maker"
#define MyAppPublisher "Atom-66"
#define MyAppURL "https://github.com/Atom-66/TileSetMapMaker"
#define MyAppExeName "TileSetMapMaker.exe"

[Setup]
; Stable GUID across all versions so upgrades replace in-place cleanly without duplicates
AppId={{7B6F5C42-8E1D-4A93-B2A5-3F19C8E4D601}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
DisableDirPage=no
UsePreviousAppDir=yes
UsePreviousGroup=yes
UsePreviousTasks=yes
; Per-user install by default (no UAC needed for install or auto-updates);
; users can choose system-wide installation via dialog, and the updater can pass
; /CURRENTUSER or /ALLUSERS explicitly so upgrades always match the existing install mode.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\..\LICENSE
OutputDir={#MyOutputDir}
OutputBaseFilename={#MyOutputBaseFilename}
SetupIconFile={#MyIconFile}
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
CloseApplicationsFilter=*.exe
RestartApplications=yes
ShowLanguageDialog=auto
VersionInfoVersion={#MyAppVersion}.0
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoDescription={#MyAppName} Installer
VersionInfoCompany={#MyAppPublisher}
VersionInfoCopyright=Copyright (C) 2026 Atom-66 (GPL-2.0-or-later)

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "polish"; MessagesFile: "compiler:Languages\Polish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Fixed executable filename so shortcuts, taskbar pins, and upgrades remain stable
Source: "{#MySourceExe}"; DestDir: "{app}"; DestName: "{#MyAppExeName}"; Flags: ignoreversion
; Distribution metadata marker used by the application and auto-updater to identify Windows Installed
Source: "{#MyDistributionJson}"; DestDir: "{app}"; DestName: "distribution.json"; Flags: ignoreversion
; Required GPL-2.0-or-later license & attribution notices
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\LICENSE.pl.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\AUTHORS.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Comment: "2D Tile Map Editor"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; Comment: "2D Tile Map Editor"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

; Note on Uninstall:
; Inno Setup removes ONLY the files installed above, shortcuts, and its own Add/Remove
; Programs registry entry. User configuration (%APPDATA%\TileSetMapMaker,
; %LOCALAPPDATA%\TileSetMapMaker), projects (.tmmap), tilesets, and custom data are
; strictly preserved by default.
