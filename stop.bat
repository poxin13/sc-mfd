@echo off
rem Stops this version. It's asked to close first, so it can turn the MFD screen back on.
cd /d "%~dp0"
if not exist my-setup\scmfd.pid exit /b 0
set /p PID=<my-setup\scmfd.pid
rem After a restart, Windows may have given this number to another program: only ever stop the MFD app.
powershell -NoProfile -Command "if ((Get-CimInstance Win32_Process -Filter 'ProcessId=%PID%').CommandLine -notmatch 'scmfd') { exit 1 }"
if errorlevel 1 goto clean
taskkill /pid %PID% >nul 2>&1
for /l %%i in (1,1,10) do (
  tasklist /fi "PID eq %PID%" /fo csv /nh | "%SystemRoot%\System32\find.exe" /i "python" >nul || goto clean
  ping -n 2 127.0.0.1 >nul
)
taskkill /pid %PID% /f >nul 2>&1
:clean
del my-setup\scmfd.pid >nul 2>&1
exit /b 0
