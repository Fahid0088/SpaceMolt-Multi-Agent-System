@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto dependencies
python -m venv .venv
if errorlevel 1 goto failed
:dependencies
".venv\Scripts\python.exe" -B -m scripts.check_dependencies
if not errorlevel 1 goto menu
".venv\Scripts\python.exe" -m pip --disable-pip-version-check install -r requirements.txt
if errorlevel 1 goto failed
:menu
".venv\Scripts\python.exe" -B run_assignment.py
if errorlevel 1 goto failed
exit /b 0
:failed
echo.
echo Setup or execution failed. Read the message above before retrying.
pause
exit /b 1
