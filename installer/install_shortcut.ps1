# 思路 Silo 桌面快捷方式安装脚本
#
# 在用户桌面创建 "思路 Silo.lnk", 双击即启动 (无控制台, 带图标)。
# 也可放开始菜单。
#
# 用法: powershell -ExecutionPolicy Bypass -File installer\install_shortcut.ps1

param(
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

# 定位项目根 (脚本在 installer/ 下)
$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$siloRoot = Split-Path -Parent $scriptDir
$launcher = Join-Path $scriptDir "launch.vbs"
$icon = Join-Path $scriptDir "silo.ico"

if (-not (Test-Path $launcher)) {
    Write-Error "找不到启动器: $launcher"
    exit 1
}
if (-not (Test-Path $icon)) {
    Write-Warning "图标不存在: $icon (快捷方式将无自定义图标)"
}

$desktop = [Environment]::GetFolderPath("Desktop")
$lnkPath = Join-Path $desktop "思路 Silo.lnk"
$startMenu = [Environment]::GetFolderPath("Programs")
$startMenuLnk = Join-Path $startMenu "思路 Silo.lnk"

if ($Uninstall) {
    foreach ($p in @($lnkPath, $startMenuLnk)) {
        if (Test-Path $p) {
            Remove-Item $p -Force
            Write-Host "✓ 已删除: $p"
        }
    }
    Write-Host "完成卸载快捷方式"
    exit 0
}

# 用 wscript.exe 运行 .vbs (无窗口)
$shell = New-Object -ComObject WScript.Shell

# 桌面快捷方式
$lnk = $shell.CreateShortcut($lnkPath)
$lnk.TargetPath = "$env:WINDIR\System32\wscript.exe"
$lnk.Arguments = "`"$launcher`""
$lnk.WorkingDirectory = $siloRoot
$lnk.IconLocation = if (Test-Path $icon) { "$icon,0" } else { "" }
$lnk.Description = "思路 Silo - 本地优先的智能事务助手 (双击启动, 自动带起微信)"
$lnk.WindowStyle = 7  # 最小化 (实际 wscript 无窗口, 此项基本无效)
$lnk.Save()
Write-Host "✓ 桌面快捷方式已创建: $lnkPath"

# 开始菜单快捷方式
try {
    $lnk2 = $shell.CreateShortcut($startMenuLnk)
    $lnk2.TargetPath = "$env:WINDIR\System32\wscript.exe"
    $lnk2.Arguments = "`"$launcher`""
    $lnk2.WorkingDirectory = $siloRoot
    $lnk2.IconLocation = if (Test-Path $icon) { "$icon,0" } else { "" }
    $lnk2.Description = "思路 Silo"
    $lnk2.Save()
    Write-Host "✓ 开始菜单快捷方式已创建: $startMenuLnk"
} catch {
    Write-Warning "开始菜单快捷方式创建失败 (非致命): $_"
}

Write-Host ""
Write-Host "🎉 完成! 双击桌面 '思路 Silo' 图标即可启动。"
Write-Host "   启动时会自动带起微信 (若未运行且开启了联动)。"
