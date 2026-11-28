@echo off
chcp 65001 >nul
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -X utf8 "%~dp0scripts\compliance_checker.py"
pause
