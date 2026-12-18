@echo off
setlocal
cd /d "%~dp0"
set "STREAMCUT_SHARE_EDITORIAL_VAULT=%USERPROFILE%\Documents\AI-Vault-v1"
if not "%~1"=="" set "STREAMCUT_SHARE_EDITORIAL_VAULT=%~f1"
py -3.14 streamcut_vault_context.py "%STREAMCUT_SHARE_EDITORIAL_VAULT%"
if errorlevel 1 (
  echo No usable notes. Check the vault path or drag the vault folder onto this launcher.
  pause
  exit /b 1
)
echo New job snapshots save the included notes locally and send them with cloud editorial requests.
echo Up to four labelled caption examples may include archived ratings. Feedback comments stay local.
echo Up to 4000 characters per request. Existing snapshots keep their saved notes on resume.
choice /C YN /M "Allow this for this session and launch the development build"
if not "%errorlevel%"=="1" exit /b 0
call Launch_StreamCut_Local.bat
