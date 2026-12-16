@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-qf-bot.ps1" %*
endlocal
