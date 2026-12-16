<#
.SYNOPSIS
  一键重新安装依赖、校验类型并打包「量融智枢」Windows 独立桌面客户端安装包 (QF-Bot-*-setup.exe)。
.EXAMPLE
  .\scripts\build-desktop-installer.ps1
  .\scripts\build-desktop-installer.ps1 -CleanAfterBuild
#>
param(
  [switch]$CleanAfterBuild
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$AppDir = Join-Path $Root "app"
Set-Location $AppDir

Write-Host "[1/3] 使用 pnpm@10.33.0 安装桌面端依赖..." -ForegroundColor Cyan
npm.cmd exec --yes pnpm@10.33.0 -- install

Write-Host "[2/3] 运行全量 TypeScript 类型检查..." -ForegroundColor Cyan
npm.cmd exec --yes pnpm@10.33.0 -- run typecheck

Write-Host "[3/3] 执行 Windows 桌面端完整构建与 NSIS 安装包封装..." -ForegroundColor Cyan
npm.cmd exec --yes pnpm@10.33.0 -- run package:win

Write-Host "`n构建完成，产物位于: $AppDir\release" -ForegroundColor Green
Get-ChildItem "$AppDir\release" -File | Select-Object Name, @{N='SizeMB';E={[math]::Round($_.Length/1MB,2)}}

if ($CleanAfterBuild) {
  Write-Host "清理中间构建缓存 (app/node_modules)..." -ForegroundColor Yellow
  Remove-Item "$AppDir\node_modules" -Recurse -Force -ErrorAction SilentlyContinue
}
