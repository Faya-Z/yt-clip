@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
echo This one-time setup publishes the reviewed source-only snapshot to the PUBLIC repository Faya-Z/yt-clip, branch streamcut-web.
echo It never stages your local jobs, footage, settings, or account credentials.
echo Close StreamCut before continuing. Git for Windows and GitHub write access are required.
choice /C YN /M "Publish the bundled source and enable automatic updates"
if errorlevel 2 exit /b 0
py -3.14 "%~dp0setup_git_updates.py"
if errorlevel 1 echo Setup not completed. No forced push or reset was used.
pause
