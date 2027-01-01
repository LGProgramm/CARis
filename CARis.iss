[Setup]
AppId={{858E38D5-FCB3-4307-B959-56EE5FB4C43B}
AppName=CARis
AppVersion=0.1.0
AppPublisher=LGProgramm
AppPublisherURL=https://github.com/LGProgramm/CARis
DefaultDirName={autopf}\CARis
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UsePreviousPrivileges=yes
UsePreviousAppDir=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DisableProgramGroupPage=yes
DisableDirPage=auto
OutputDir=installer
OutputBaseFilename=CARis-Setup-0.1.0-x64
SetupIconFile=CARis.ico
UninstallDisplayIcon={app}\CARis.exe
WizardStyle=modern
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "Verknüpfung auf dem Desktop erstellen"; Flags: unchecked

[Files]
Source: "dist\CARis\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\CARis"; Filename: "{app}\CARis.exe"
Name: "{autodesktop}\CARis"; Filename: "{app}\CARis.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\CARis.exe"; Description: "CARis starten"; Flags: nowait postinstall skipifsilent
