; Inno Setup 6 script: builds Speech2Note-Setup.exe from the PyInstaller one-folder build.
; Run from the speech2note/ directory:  iscc packaging\windows\speech2note.iss
; The payload (app + bundled models) is about 1.2 GB; Inno Setup 6 handles single files above 2 GB,
; so no disk spanning is needed.
#define AppName "Speech2Note"
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#define BuildDir "..\..\dist\speech2note-gui"

[Setup]
AppId={{6F1D5C52-3B1E-4C0B-9B5A-2E7A4E1D7A10}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Speech2Note
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
UninstallDisplayIcon={app}\speech2note-gui.exe
OutputDir=..\..\dist
OutputBaseFilename=Speech2Note-Setup
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog
; The models are already compressed binary data, so a solid LZMA2 archive gains little but is slow to build.
Compression=lzma2/fast
SolidCompression=no
WizardStyle=modern
LicenseFile=..\THIRD_PARTY_NOTICES.md
DiskSpanning=no

[Files]
Source: "{#BuildDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\speech2note-gui.exe"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\speech2note-gui.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Run]
Filename: "{app}\speech2note-gui.exe"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent
