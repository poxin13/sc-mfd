@echo off
rem Goes back to your original MFD app.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "switch.ps1" -To Original -Yes
pause
