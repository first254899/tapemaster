[Setup]
AppId=ThaiTranscribe.Desktop
AppName=Thai Transcribe
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\ThaiTranscribe
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
UninstallDisplayIcon={app}\ThaiTranscribe.exe
OutputDir=..\dist
OutputBaseFilename=ThaiTranscribe-Setup-x64
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "..\dist\ThaiTranscribe\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Thai Transcribe"; Filename: "{app}\ThaiTranscribe.exe"
