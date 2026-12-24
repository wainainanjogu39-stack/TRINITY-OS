@echo off
setlocal
cd /d "%~dp0"
title TRINITY - push to GitHub
where git >nul 2>&1 || winget install -e --id Git.Git
where gh >nul 2>&1 || winget install -e --id GitHub.cli
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" winget install -e --id Python.Python.3.12 --scope user
if not exist "%PY%" (echo Python did not install. Close this window and run this file again. & pause & exit /b 1)
set "PATH=%PATH%;%ProgramFiles%\Git\cmd;%ProgramFiles%\GitHub CLI"
"%PY%" tools\github_sync.py setup %*
pause
