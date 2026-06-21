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
#define MyAppVersion "4.8.0"
#endif
#ifndef MyAppVersionTag
#define MyAppVersionTag "v4.8.0"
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
// Phase 5: 已安装版本比较 — 避免降级安装 (用户误装旧版会丢配置兼容性)
// 读取注册表里已装的版本号, 与本次安装版本比较; 若已装更新则提示并中止。
function InitializeSetup(): Boolean;
var
  InstalledVersion: String;
  NeedCompare: Boolean;
begin
  Result := True;

  // AppId 固定 (见 [Setup] AppId), 用于查注册表里的卸载信息
  if RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#emit "{B8E3A2F1-1234-5678-9ABC-DEF012345678}"}_is1', 'DisplayVersion', InstalledVersion) then
    NeedCompare := True
  else if RegQueryStringValue(HKLM32, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#emit "{B8E3A2F1-1234-5678-9ABC-DEF012345678}"}_is1', 'DisplayVersion', InstalledVersion) then
    NeedCompare := True
  else
    NeedCompare := False;

  if NeedCompare and (InstalledVersion <> '') then
  begin
    // CompareVersion: 负值=已装更旧, 0=相同, 正值=已装更新 (本次是降级)
    if CompareStr(InstalledVersion, '{#MyAppVersion}') > 0 then
    begin
      // 已装版本 > 本次版本 → 降级, 提示并中止
      SuppressibleMsgBox(
        '检测到已安装更新版本: ' + InstalledVersion + #13#10 +
        '本次安装版本: {#MyAppVersion}' + #13#10#13#10 +
        '降级安装可能导致配置/数据库不兼容。' + #13#10 +
        '如确需降级, 请先卸载现有版本 (控制面板 → 程序 → 思路 Silo → 卸载)。',
        mbError, MB_OK, IDOK);
      Result := False;
      Exit;
    end;
  end;
end;
