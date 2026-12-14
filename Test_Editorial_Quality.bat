@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (
  echo Run Start_StreamCut.bat once to prepare dependencies first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" quality_check.py
pause
