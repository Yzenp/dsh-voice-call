@echo off
cd /d "%~dp0"
where python >nul 2>&1
if errorlevel 1 (
 echo Install Python first: https://www.python.org/downloads/
 pause
 exit /b 1
)
python -X utf8 start_voice.py
pause
