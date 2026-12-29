#define Version "4.2.0"
[Setup]
AppId=QuantumProxy.App
AppName=Quantum Proxy
VersionInfoProductName=Quantum Proxy
AppVersion={#Version}
VersionInfoVersion={#Version}.0
DefaultDirName={localappdata}\Programs\QuantumProxy
PrivilegesRequired=lowest
OutputDir=..\release
OutputBaseFilename=QuantumProxy_4.2.0_Setup
SetupIconFile=..\proxy_ikon.ico
UninstallDisplayIcon={app}\QuantumProxy.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
turkish.DesktopShortcut=Masaüstü kısayolu oluştur
english.DesktopShortcut=Create a desktop shortcut

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopShortcut}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\QUANTUM_4.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\build_installer_stage\QuantumProxy\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Quantum Proxy"; Filename: "{app}\QuantumProxy.exe"
Name: "{userdesktop}\Quantum Proxy"; Filename: "{app}\QuantumProxy.exe"; WorkingDir: "{app}"; Tasks: desktopicon
