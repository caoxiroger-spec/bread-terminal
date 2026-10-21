@echo off
cd /d "%~dp0backend"
set PY=%~dp0backend\.venv\Scripts\python.exe
echo Starting backend at http://localhost:8000 ...
start "" /min cmd /c "%PY% -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload > ..\backend.log 2>&1"
