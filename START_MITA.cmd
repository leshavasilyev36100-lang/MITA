@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
if not exist "venv\Scripts\pythonw.exe" (echo Portable Python is missing. See BUILD_README.txt.& pause& exit /b 1)
start "" "venv\Scripts\pythonw.exe" "launch_mita.py"
