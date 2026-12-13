@echo off
REM Start PropSuite. Run setup.bat once first.
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" run_app.py %*
    exit /b 0
)
echo PropSuite is not set up yet - running setup.bat first...
call setup.bat
if exist ".venv\Scripts\pythonw.exe" start "" ".venv\Scripts\pythonw.exe" run_app.py %*
