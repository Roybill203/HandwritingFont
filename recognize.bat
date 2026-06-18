@echo off
chcp 65001 >nul
cd /d "%~dp0"

set PYTHON=%USERPROFILE%\.workbuddy\binaries\python\envs\paddleocr\Scripts\python.exe

if not exist "%PYTHON%" (
    echo [ERROR] PaddleOCR Python not found
    echo Expected at: %PYTHON%
    pause
    exit /b 1
)

:: Image path: argument or prompt
if "%~1"=="" (
    echo.
    echo === Handwriting Font Recognition (PaddleOCR) ===
    echo.
    echo Drag an image onto this file, or type its path:
    echo   recognize.bat "photo.jpg"
    echo.
    set /p IMG="Image path: "
) else (
    set "IMG=%~1"
)

if not exist "%IMG%" (
    echo [ERROR] File not found: %IMG%
    pause
    exit /b 1
)

set OUT_DIR=%~dp0recognition_output
set CHARSET=%~dp0charset.txt
if not exist "%CHARSET%" set CHARSET=%~dp0test_chars.txt

:: Create a default charset if none exists
if not exist "%CHARSET%" (
    echo ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 > "%CHARSET%"
    echo [INFO] Using default charset: A-Z, 0-9
)

:: Read charset
setlocal enabledelayedexpansion
set CHARS=
for /f "usebackq delims=" %%a in ("%CHARSET%") do set CHARS=!CHARS!%%a
endlocal & set CHARS=%CHARS%

echo.
echo Image:    %IMG%
echo Output:   %OUT_DIR%
echo Engine:   PaddleOCR (PP-OCRv6_medium_det)
echo.

echo [1/3] Loading model...
"%PYTHON%" "%~dp0run_recognition.py" "%IMG%" "%CHARS%" "%OUT_DIR%" --engine paddleocr

echo.
echo [OK] Done! Opening output folder...
explorer "%OUT_DIR%"
pause
