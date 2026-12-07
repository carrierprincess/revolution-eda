; SPDX-License-Identifier: MPL-2.0
;
; RevoEDA — Independent fork of Revolution EDA
; Copyright (c) 2024-2026 Revolution Semiconductor
; Copyright (c) 2026 carrierprincess

; Inno Setup script for RevoEDA
; Metadata mirrors nuitka-project directives in revoeda.py.
;
; Build steps (example):
; 1) Run build_windows.ps1 to generate Nuitka standalone output.
; 2) Compile this script with ISCC.
;
; Optional command-line override example:
; iscc /DSourceRoot="C:\Users\<name>\dist\revolution-eda\windows-amd64-py3.14\revoeda" revoeda_installer.iss

#define MyAppName "RevoEDA"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "carrierprincess"
#define MyAppExeName "revoeda.exe"
#define MyAppDescription "RevoEDA — Custom IC Design Environment from schematics to GDSII"

; Default source folder matches build_windows.ps1 output convention.
; Override with /DSourceRoot="..." when invoking ISCC if needed.
#ifndef SourceRoot
  #define SourceRoot "..\dist\revolution-eda\windows-amd64-py3.13\revoeda"
#endif

[Setup]
AppId={{A1E66BA1-C9D0-4B57-BD23-08F78E6A4F8A}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppComments={#MyAppDescription}
AppCopyright=Copyright (c) 2026 carrierprincess; 2024-2026 Revolution Semiconductor
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
LicenseFile=..\LICENSE.txt
OutputDir=..\dist\installer
OutputBaseFilename=revoeda-{#MyAppVersion}-windows-x64-setup
SetupIconFile=..\revoedaEditor\resources\revoedaCoreLogo.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
Source: "{#SourceRoot}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{userprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent; WorkingDir: "{app}"

