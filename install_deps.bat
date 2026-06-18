@echo off
cd /d "%~dp0"
set PYTHON=C:\Python314\python.exe
if not exist "%PYTHON%" (
    echo ERROR: Python not found at %PYTHON%
    pause
    exit /b 1
)
echo Installing dependencies...
"%PYTHON%" -m pip install --upgrade reportlab Pillow opencv-python
echo.
echo Done! Press any key to exit.
pause
