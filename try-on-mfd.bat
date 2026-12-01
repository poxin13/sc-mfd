@echo off
rem Puts this version on your MFD. It asks first, and won't do anything while Star Citizen is running.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "switch.ps1" -To New
pause
