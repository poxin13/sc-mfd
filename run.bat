@echo off
rem Starts this version on the MFD, or restarts it if it's already running. It won't start while another MFD app
rem is running, so use try-on-mfd.bat to switch from your original one.
cd /d "%~dp0"
set "PY=.venv\Scripts\pythonw.exe"
rem until this version has its own setup, it uses the main project's Python
if not exist "%PY%" set "PY=..\.venv\Scripts\pythonw.exe"
if not exist "%PY%" (
  echo Python isn't set up yet. Run setup.bat in the main folder first.
  pause
  exit /b 1
)
call "%~dp0stop.bat"
start "" "%PY%" -m scmfd %*
