@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" mobile.py
if errorlevel 1 pause
