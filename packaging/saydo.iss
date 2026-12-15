; Windows installer for Saydo (Inno Setup 6). Built in CI: iscc /DVersion=0.1.0 packaging\saydo.iss
#ifndef Version
  #define Version "0.1.0"
#endif

[Setup]
AppId={{6E0B2D4A-7C55-4C8E-9D3A-5A7F1E2B9C10}
AppName=Saydo
AppVersion={#Version}
AppPublisher=Shahan
AppPublisherURL=https://shahan27348.github.io/saydo/
DefaultDirName={autopf}\Saydo
DefaultGroupName=Saydo
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Saydo-Setup-{#Version}-windows-x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\LICENSE

[Files]
Source: "..\dist\Saydo.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\cli\saydo.exe"; DestDir: "{app}\bin"; Flags: ignoreversion

[Icons]
Name: "{group}\Saydo"; Filename: "{app}\Saydo.exe"
Name: "{autodesktop}\Saydo"; Filename: "{app}\Saydo.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Run]
Filename: "{app}\Saydo.exe"; Description: "Open Saydo now"; Flags: nowait postinstall skipifsilent
