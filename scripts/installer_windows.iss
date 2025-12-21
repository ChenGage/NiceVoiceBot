[Setup]
AppName=NiceVoiceBot
AppVersion=1.0.0
DefaultDirName={pf}\NiceVoiceBot
DefaultGroupName=NiceVoiceBot
OutputBaseFilename=NiceVoiceBotInstaller
Compression=lzma
SolidCompression=yes

[Files]
Source: "{#SourcePath}\..\dist\server.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourcePath}\..\dist\static\*"; DestDir: "{app}\static"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#SourcePath}\..\dist\bin\*"; DestDir: "{app}\bin"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\NiceVoiceBot"; Filename: "{app}\server.exe"

[Run]
Filename: "{app}\server.exe"; Description: "Start NiceVoiceBot"; Flags: nowait postinstall skipifsilent
