@echo off
setlocal
cd /d "%~dp0"
title StreamCut
where ffmpeg >nul 2>&1
if errorlevel 1 goto missing
where ffprobe >nul 2>&1
if errorlevel 1 goto missing
set "PYTHONUTF8=1"
py -3.12 -c "import struct;assert struct.calcsize('P')==8" >nul 2>&1
if not errorlevel 1 (
    py -3.12 app.py
    goto done
)
py -3.13 -c "import struct;assert struct.calcsize('P')==8" >nul 2>&1
if not errorlevel 1 (
    py -3.13 app.py
    goto done
)
python -c "import struct,sys; assert struct.calcsize('P')==8 and sys.version_info[:2] in ((3,12),(3,13))" >nul 2>&1
if errorlevel 1 goto python
python app.py
:done
if not errorlevel 1 exit /b 0
pause
exit /b 1
:python
echo Install 64-bit Python 3.12 with the py launcher and Tk support.
pause
exit /b 1
:missing
echo FFmpeg and ffprobe are required. Add their bin folder to PATH and restart.
pause
exit /b 1
