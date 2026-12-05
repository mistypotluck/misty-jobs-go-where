@echo off
setlocal
cd /d "%~dp0"

set "PY_EXE=%LOCALAPPDATA%\Python\bin\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=python"

echo Starting MistyJobsGoWhere on http://127.0.0.1:8765 ...
"%PY_EXE%" "%~dp0app.py" --port 8765 --open-browser
pause
