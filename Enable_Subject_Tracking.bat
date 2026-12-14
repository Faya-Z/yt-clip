@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
 echo Start StreamCut once to create its environment first.
 pause
 exit /b 1
)
choice /C YN /M "Install optional OpenCV computer vision in the local app environment (no AI subscription use)"
if errorlevel 2 exit /b 0
".venv\Scripts\python.exe" -m pip install --only-binary=:all: "opencv-python-headless>=4.12,<5"
if errorlevel 1 goto fail
".venv\Scripts\python.exe" -c "import cv2,numpy; print('Tracking available:',cv2.__version__)"
if errorlevel 1 goto fail
echo Restart StreamCut to use Follow subject framing.
pause
exit /b 0
:fail
echo Installation failed. All existing framing modes remain available.
pause
exit /b 1
