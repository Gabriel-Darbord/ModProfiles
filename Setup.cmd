@echo off
rem Installs or repairs Monster Hunter Profiles on this PC. Safe to run again.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Setup.ps1"
pause
