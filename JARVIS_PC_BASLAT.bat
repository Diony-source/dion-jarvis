@echo off
cd /d "%~dp0pc-core"
start "" "http://127.0.0.1:8765"
".venv\Scripts\python.exe" -m uvicorn jarvis_core.server:app --host 0.0.0.0 --port 8765
