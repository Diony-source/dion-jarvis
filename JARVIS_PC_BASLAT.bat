@echo off
cd /d "%~dp0pc-core"
start "" ".venv\Scripts\pythonw.exe" -m jarvis_core.desktop_app
exit
