# =============================================================================
# 思路 Silo — 便携版打包脚本
# =============================================================================
# 用法 (PowerShell):
#   .\installer\portable.ps1 -Version 1.0.0a0
#
# 产物: dist\Silo-Portable-<version>.zip
# =============================================================================

param(
    [Parameter(Mandatory=$false)]
    [string]$Version = "1.0.0a0",

    [Parameter(Mandatory=$false)]
    [string]$OutputDir = "..\dist"
)

$ErrorActionPreference = "Stop"

Write-Host "=== 思路 Silo 便携版打包 ===" -ForegroundColor Cyan
Write-Host "版本: $Version"
$InstallerVersion = if ($Version.StartsWith("v")) { $Version } else { "v$Version" }

# 检查 PyInstaller 产物是否存在
$buildDir = Join-Path $OutputDir "silo"
if (-not (Test-Path $buildDir)) {
    Write-Host "PyInstaller 产物不存在: $buildDir" -ForegroundColor Red
    Write-Host "请先运行: pyinstaller installer\silo.spec --clean --noconfirm" -ForegroundColor Yellow
    exit 1
}

$exePath = Join-Path $buildDir "silo.exe"
if (-not (Test-Path $exePath)) {
    Write-Host "silo.exe 不存在: $exePath" -ForegroundColor Red
    exit 1
}

# 创建临时目录结构
$tempDir = Join-Path $env:TEMP "silo-portable-$Version"
if (Test-Path $tempDir) { Remove-Item $tempDir -Recurse -Force }
New-Item -ItemType Directory -Path $tempDir -Force | Out-Null

# 复制构建产物
$appDir = Join-Path $tempDir "Silo"
Copy-Item -Path $buildDir -Destination $appDir -Recurse

# 添加便携版标记文件 (应用检测到此文件时使用相对路径)
$markerPath = Join-Path $appDir "portable.txt"
Set-Content -Path $markerPath -Value "This is a portable build of Silo." -Encoding UTF8

# 添加 README
$readmePath = Join-Path $appDir "README-PORTABLE.txt"
Set-Content -Path $readmePath -Value @"
思路 Silo 便携版 $Version
==========================

解压即用, 无需安装。

启动: 双击 silo.exe
数据: 保存在 silo.exe 同级的 data/ 目录 (便携模式)
卸载: 直接删除整个文件夹

注意: 便携版不包含自动更新功能。
如需自动更新, 请下载安装版: Silo-Setup-$InstallerVersion.exe

官网: https://github.com/yry1816186-pixel/Silo
"@ -Encoding UTF8

# 打包为 zip
$zipPath = Join-Path $OutputDir "Silo-Portable-$Version.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }

Write-Host "压缩中..."
Compress-Archive -Path (Join-Path $tempDir "*") -DestinationPath $zipPath -CompressionLevel Optimal

# 清理临时目录
Remove-Item $tempDir -Recurse -Force

$size = (Get-Item $zipPath).Length / 1MB
Write-Host ""
Write-Host "✓ 便携版打包完成" -ForegroundColor Green
Write-Host "  文件: $zipPath"
Write-Host "  大小: $([math]::Round($size, 1)) MB"
