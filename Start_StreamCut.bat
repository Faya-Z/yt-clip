@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
py -3.14 "%~dp0update_streamcut.py"
if errorlevel 1 (
  echo StreamCut did not start. Read the update message above.
  pause
  exit /b 1
)
call "%~dp0Launch_StreamCut_Local.bat"
exit /b %errorlevel%
