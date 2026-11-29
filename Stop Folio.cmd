@echo off
"%~dp0runtime\python.exe" "%~dp0launcher.py" --stop %*
if errorlevel 1 pause
