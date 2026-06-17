; =============================================================================
; 思路 Silo — Inno Setup 安装脚本
; =============================================================================
; 编译命令 (需安装 Inno Setup):
;   iscc "/DMyAppVersion=4.0.0" "/DMyAppVersionTag=v4.0.0" installer/silo.iss
;
; 产物: dist/Silo-Setup-vx.y.z.exe
; =============================================================================

#define MyAppName "思路 Silo"
#define MyAppNameEn "Silo"
#ifndef MyAppVersion
#define MyAppVersion "4.0.0"
#endif
#ifndef MyAppVersionTag
#define MyAppVersionTag "v4.0.0"
#endif
#ifndef MyOutputDir
#define MyOutputDir "..\dist"
#endif
#define MyAppPublisher "思路 Silo Contributors"
#define MyAppURL "https://github.com/yry1816186-pixel/Silo"
#define MyAppExeName "silo.exe"

[Setup]
AppId={{B8E3A2F1-1234-5678-9ABC-DEF012345678}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}/issues
AppUpdatesURL={#MyAppURL}/releases
DefaultDirName={autopf}\{#MyAppNameEn}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir={#MyOutputDir}
OutputBaseFilename=Silo-Setup-{#MyAppVersionTag}
SetupIconFile=silo.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
; 支持静默安装: /SILENT /VERYSILENT
; 支持多语言 (中英文)
ShowLanguageDialog=auto

[Languages]
Name: "chinesesimp"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "startup"; Description: "开机启动 {#MyAppName}"; GroupDescription: "其他选项:"

[Files]
; PyInstaller 产物 (整个 silo 目录)
Source: "..\dist\silo\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
; 安装后启动
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 卸载时清理 (但保留用户数据 %%APPDATA%%/silo)
Type: filesandordirs; Name: "{app}"

[Code]
function InitializeSetup(): Boolean;
begin
  Result := True;
end;
