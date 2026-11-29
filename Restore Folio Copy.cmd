@echo off
setlocal
cd /d "%~dp0"
"%~dp0runtime\python.exe" "%~dp0launcher.py" --restore %*
if errorlevel 1 pause
if not errorlevel 1 pause
