@echo off
setlocal
cd /d "%~dp0"

set "PY_EXE=%LOCALAPPDATA%\Python\bin\python.exe"
if not exist "%PY_EXE%" set "PY_EXE=python"

if not exist "%~dp0data" mkdir "%~dp0data"
"%PY_EXE%" "%~dp0monitor.py" --trigger scheduled >> "%~dp0data\scheduled_monitor.log" 2>&1
