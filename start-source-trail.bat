@echo off
cd /d "%~dp0"
py -3 -c "import PySide6.QtWidgets" 2>nul
if errorlevel 1 (
    echo Install the desktop dependency first: py -3 -m pip install -r requirements-desktop.txt
    pause
    exit /b 1
)
py -3 app.py
if errorlevel 1 pause
