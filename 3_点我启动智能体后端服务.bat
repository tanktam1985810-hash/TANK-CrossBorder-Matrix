@echo off
chcp 65001 >nul
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=python"
echo ========================================================
echo   TASTAKE Agent Backend API (Coze / Dify / GitHub)
echo   Docs: http://localhost:8000/docs
echo ========================================================
cd /d "%~dp0"
"%PY%" -X utf8 -m uvicorn server.app:app --host 0.0.0.0 --port 8000
pause
