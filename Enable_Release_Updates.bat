@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
echo This one-time setup publishes the committed StreamCut source to the PUBLIC GitHub repository Faya-Z/yt-clip on streamcut-release.
echo No Jobs, footage, account settings or credentials are staged. Production is unchanged.
echo Stop StreamCut before continuing. GitHub write access is required.
choice /C YN /M "Publish the verified source and enable release updates"
if errorlevel 2 exit /b 0
py -3.14 "%~dp0setup_release_updates.py"
if errorlevel 1 echo Setup not completed. No forced push or reset was used.
pause
