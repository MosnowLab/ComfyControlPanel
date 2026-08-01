@echo off
chcp 65001 >nul
title ComfyUI Control Panel
cd /d "%~dp0"

set "PYTHON=c:\lu\AI\ComfyUI_windows_portable\python_embeded\python.exe"

echo ============================================
echo   ComfyUI Control Panel v1.0
echo ============================================
echo.

if not exist "%PYTHON%" (
    echo [ERROR] Cannot find Python: %PYTHON%
    echo Please verify ComfyUI installation path.
    pause
    exit /b 1
)

"%PYTHON%" -c "import PySide6" 2>nul
if errorlevel 1 (
    echo First run, installing dependencies...
    "%PYTHON%" -m pip install PySide6 Pillow PyYAML
    echo.
)

echo Starting control panel...
echo.

"%PYTHON%" main.py

if errorlevel 1 (
    echo.
    echo [ERROR] Failed to start! Check error output above.
    pause
)
