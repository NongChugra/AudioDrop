@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  if exist "D:\Programing\Tools\Python\Python312\python.exe" (
    "D:\Programing\Tools\Python\Python312\python.exe" -m venv .venv
  ) else (
    python -m venv .venv
  )
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 pause
