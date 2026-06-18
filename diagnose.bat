@echo off
chcp 65001 >nul
cd /d "%~dp0"

set PYTHON=%USERPROFILE%\.workbuddy\binaries\python\envs\paddleocr\Scripts\python.exe

if "%~1"=="" (
    echo Usage: diagnose.bat "path\to\photo.jpg"
    pause
    exit /b 1
)

echo Running diagnosis on: %~1
echo Output will be in: diagnose_output\
echo.

"%PYTHON%" "%~dp0diagnose.py" "%~1"

echo.
explorer "%~dp0diagnose_output"
pause
