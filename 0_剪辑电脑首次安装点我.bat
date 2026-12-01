@echo off
chcp 65001 >nul
echo ========================================================
echo   TANK CrossBorder Matrix - First-Time One-Click Setup
echo ========================================================
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" (
  where python >nul 2>nul && (
    for /f "delims=" %%i in ('where python') do (
      echo %%i | findstr /i "WindowsApps" >nul || set "PY=%%i"
    )
  )
)
if not exist "%PY%" (
  echo [1/4] Installing Python 3.12 via winget, please wait...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements --silent
  set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
if not exist "%PY%" (
  echo [ERROR] Python 3.12 not detected. Please install from https://www.python.org/downloads/ and check "Add python.exe to PATH".
  pause
  exit /b 1
)
echo [2/4] Checking FFmpeg...
where ffmpeg >nul 2>nul || (
  echo Installing FFmpeg via winget, please wait...
  winget install -e --id Gyan.FFmpeg --accept-package-agreements --accept-source-agreements --silent
)
echo [3/4] Installing Web Studio & Video Engine packages...
"%PY%" -m pip install -U pip fastapi uvicorn python-multipart python-dotenv pydantic httpx pyJianYingDraft edge-tts pillow openpyxl numpy
echo [4/4] Initializing multi-category assets folders...
cd /d "%~dp0"
"%PY%" -X utf8 "%~dp0scripts\batch_mix.py" --init
echo.
echo ========================================================
echo   DONE! Now double-click 00_点我打开TANK跨境矩阵工作台.bat
echo ========================================================
pause
