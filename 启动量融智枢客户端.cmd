@echo off
chcp 65001 >nul
set "EXE=%~dp0app\release\win-unpacked\QF-Bot.exe"
if exist "%EXE%" (
  start "" "%EXE%"
  exit /b 0
)
echo [量融智枢] 本机未检测到已打包的 app\release\win-unpacked\QF-Bot.exe。
echo 请任选以下方式获取或重建客户端：
echo   1. 直接下载已发布的 Windows 安装包（参见 docs\HANDOFF_AND_REBUILD.md 中的天翼/夸克/GitHub 三通道链接）
echo   2. 在 PowerShell 中运行 .\scripts\build-desktop-installer.ps1 从源码重新打包
echo   3. 在 PowerShell 中运行 .\scripts\start-qf-bot.ps1 以开发/运行态启动工作台
pause
