@echo off
cd /d "%~dp0"

set PYTHON=C:\Python314\python.exe

if not exist "%PYTHON%" (
    echo ERROR: Python not found at %PYTHON%
    echo Please install Python 3.14
    pause
    exit /b 1
)

echo ==========================================
echo   Handwriting Font Tool - Starting...
echo ==========================================
echo.

"%PYTHON%" "%~dp0main.py"

if errorlevel 1 (
    echo.
    echo ERROR: Program exited with code %errorlevel%
    pause
)
