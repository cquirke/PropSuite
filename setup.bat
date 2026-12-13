@echo off
REM One-time setup: creates a private Python environment (.venv) and installs PropSuite's packages.
cd /d "%~dp0"
echo.
echo  PropSuite setup (Version 0 prototype)
echo  -------------------------------------
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -m venv .venv
) else (
    python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
    echo.
    echo  Could not create the environment. Install Python 3.12+ from python.org
    echo  and tick "Add python.exe to PATH", then run setup.bat again.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo  Installing the required packages failed - please send the text above to the propulsion lead.
    pause
    exit /b 1
)
echo.
echo  Installing optional engines (RocketPy, NASA CEA). It is OK if this part fails.
".venv\Scripts\python.exe" -m pip install -r requirements-optional.txt
echo.
echo  Done. Double-click PropSuite.bat to start.
pause
