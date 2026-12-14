@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto checkdeps
py -3.14 -c "import struct; assert struct.calcsize('P') == 8" >nul 2>&1
if errorlevel 1 goto missing
 echo This is an isolated cloud connection proof of concept. No stream will be downloaded.
 echo It uses your ChatGPT plan only, not a separately billed API key.
 echo Disable extra credit usage in ChatGPT Settings - Usage before testing.
 choice /C YN /M "Create a local environment and install PyJWT and Pillow from PyPI"
 if errorlevel 2 exit /b 0
 py -3.14 -m venv .venv
 if errorlevel 1 goto failed
 goto installdeps
:checkdeps
"%PY%" -c "import jwt, cryptography, PIL" >nul 2>&1
if not errorlevel 1 goto run
choice /C YN /M "Install the required Python dependencies from PyPI"
if errorlevel 2 exit /b 0
:installdeps
"%PY%" -m pip install "PyJWT[crypto]>=2.10,<3" "Pillow>=11,<14"
if errorlevel 1 goto failed
:run
"%PY%" pipeline.py smoke
pause
exit /b 0
:missing
echo Python 3.14 x64 with the py launcher is required for this test.
pause
exit /b 1
:failed
echo Setup failed. No sign-in or AI request performed.
pause
exit /b 1
