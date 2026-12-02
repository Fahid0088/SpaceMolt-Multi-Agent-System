@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  python -m venv .venv
  .venv\Scripts\python.exe -m pip install -r requirements.txt
)
set PYTHONIOENCODING=utf-8
.venv\Scripts\python.exe run_mas.py run
pause
