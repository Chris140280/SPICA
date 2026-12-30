#pragma parseroption -1-
; ============================================================================
; SPICA - Survey Pipeline for Identifying Celestial Anomalies
; Inno-Setup-Skript fuer den Windows-Installer (Onedir-Build)
;
; Kompilieren mit:
;   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
; Voraussetzung: PyInstaller-Build liegt in dist\SPICA\
; ============================================================================

#define MyAppName "SPICA"
#define MyAppFullName "SPICA - Survey Pipeline for Identifying Celestial Anomalies"
#define MyAppVersion "0.6.0"
#define MyAppPublisher "CHFDev - Christian Franke"
#define MyAppURL "https://github.com/Chris140280/SPICA"
#define MyAppExeName "SPICA.exe"
#define MyAppCliExeName "SPICA-CLI.exe"

[Setup]
; Eindeutige AppId (GUID) - bei Updates unveraendert lassen!
AppId={{8F3B2A1C-9D4E-4F7A-B2C5-1E6D8A9F0B3C}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppFullName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; Lizenz muss vor der Installation akzeptiert werden (GPL-3.0)
LicenseFile=LICENSE
InfoBeforeFile=README.md
OutputDir=installer
OutputBaseFilename=SPICA-Setup-{#MyAppVersion}
SetupIconFile=assets\spica_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppFullName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Kompletter Onedir-Build (GUI + CLI + alle Bibliotheken)
Source: "dist\SPICA\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Lizenztexte mitinstallieren
Source: "LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "THIRD_PARTY_LICENSES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{#MyAppName} (Kommandozeile)"; Filename: "{app}\{#MyAppCliExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppFullName}}"; Flags: nowait postinstall skipifsilent
