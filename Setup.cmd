@echo off
rem Installs or repairs Monster Hunter Profiles on this PC. Safe to run again.
title Monster Hunter Profiles setup
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Setup.ps1"
echo.
echo Press any key to close this window.
pause >nul
