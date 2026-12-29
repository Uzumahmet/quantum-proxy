#define Version "4.1.0"
[Setup]
AppId=QuantumProxy.App
AppName=Quantum Proxy
VersionInfoProductName=Quantum Proxy
AppVersion={#Version}
VersionInfoVersion={#Version}.0
DefaultDirName={localappdata}\Programs\QuantumProxy
PrivilegesRequired=lowest
OutputDir=..\release
OutputBaseFilename=QuantumProxy_4.1.0_Setup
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

[Files]
Source: "..\QUANTUM_4.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\build_installer_stage\QuantumProxy\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Quantum Proxy"; Filename: "{app}\QuantumProxy.exe"
