@echo off
rem Opens the panel editor in your browser. It closes by itself about 10 minutes after you close the page.
rem It never sends keys or changes your MFD.
cd /d "%~dp0"
set "PY=.venv\Scripts\pythonw.exe"
rem until this version has its own setup, it uses the main project's Python
if not exist "%PY%" set "PY=..\.venv\Scripts\pythonw.exe"
if not exist "%PY%" (
  echo Python isn't set up yet. Run setup.bat in the main folder first.
  pause
  exit /b 1
)
start "" "%PY%" -m scmfd.editor
