@echo off
cd /d "%~dp0pc-core"
".venv\Scripts\python.exe" -m jarvis_core.desktop_app
pause
