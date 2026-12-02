@echo off
rem Starts the MFD app in the tray, or restarts it if it's already running. The first time, it sets up Python for it.
cd /d "%~dp0"
set "PY=.venv\Scripts\pythonw.exe"
if not exist "%PY%" if exist "..\.venv\Scripts\pythonw.exe" set "PY=..\.venv\Scripts\pythonw.exe"
if exist "%PY%" goto start
echo Setting up Python for the MFD app. This only happens once, and takes a minute or two...
py -3 -m venv .venv 2>nul || python -m venv .venv || goto nopython
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check --quiet -r requirements.txt || goto nopackages
:start
start "" "%PY%" -m scmfd --replace %*
exit /b 0
:nopython
echo Python 3 isn't installed. Get it from https://www.python.org/downloads/ (tick "Add python.exe to PATH"), then run this again.
pause
exit /b 1
:nopackages
echo Couldn't download what the MFD app needs. Check the internet connection, then run this again.
rmdir /s /q .venv
pause
exit /b 1
