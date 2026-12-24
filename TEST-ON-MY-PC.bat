@echo off
cd /d "%~dp0"
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" winget install -e --id Python.Python.3.12 --scope user
if not exist "%PY%" (echo Python did not install. Close this window and run this file again. & pause & exit /b 1)
"%PY%" -m pip install -q cryptography pypdf
"%PY%" tools\try_local.py
pause
