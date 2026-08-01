@echo off
chcp 65001 >nul
title Build ComfyUI Control Panel EXE
cd /d "%~dp0"

set "PYTHON=c:\lu\AI\ComfyUI_windows_portable\python_embeded\python.exe"

echo ============================================
echo   Build ComfyUI Control Panel EXE
echo ============================================
echo.

"%PYTHON%" -m pip install pyinstaller PySide6 Pillow PyYAML --quiet 2>nul

echo Building EXE (using spec file)...
echo.

"%PYTHON%" -m PyInstaller --noconfirm ComfyUIControlPanel.spec

echo.
if exist "dist\comfyUI 控制面板.exe" (
    echo SUCCESS!
    echo EXE located at: dist\comfyUI 控制面板.exe
    echo.
    echo Copy the exe to any location to use it.
) else (
    echo FAILED! Check error messages above.
)

echo.
pause
