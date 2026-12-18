@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto checkdeps
py -3.14 -c "import struct; assert struct.calcsize('P') == 8" >nul 2>&1
if errorlevel 1 goto failed
choice /C YN /M "Create local Python environment and install StreamCut requirements"
if errorlevel 2 exit /b 0
py -3.14 -m venv .venv
if errorlevel 1 goto failed
:checkdeps
"%PY%" -c "import jwt, cryptography, PIL, fastapi, uvicorn, starlette; from importlib.metadata import version; assert tuple(map(int, version('starlette').split('.')[:2])) >= (0,49)" >nul 2>&1
if not errorlevel 1 goto checkffmpeg
choice /C YN /M "Install missing local web application requirements from PyPI"
if errorlevel 2 exit /b 0
"%PY%" -m pip install -r requirements-web.txt
if errorlevel 1 goto failed
:checkffmpeg
where ffmpeg >nul 2>&1
if errorlevel 1 goto noffmpeg
where ffprobe >nul 2>&1
if errorlevel 1 goto noffmpeg
if defined STREAMCUT_SHARE_EDITORIAL_VAULT (
  echo Running offline StreamCut vault checks...
  "%PY%" vault_preflight.py
  if errorlevel 1 goto failed
)
"%PY%" web_app.py
if errorlevel 1 goto failed
exit /b 0
:noffmpeg
echo FFmpeg and FFprobe must be on PATH before running the application.
pause
exit /b 1
:failed
echo Setup or launch failed. Read the error above. No automatic paid fallback.
pause
exit /b 1
