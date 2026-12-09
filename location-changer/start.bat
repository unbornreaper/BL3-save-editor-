@echo off
rem iPhone Location Changer - Windows launcher. Run as Administrator.
cd /d "%~dp0"

net session >nul 2>&1
if errorlevel 1 (
  echo This needs Administrator rights for the iOS 17+ tunnel.
  echo Right-click start.bat and choose "Run as administrator".
  pause
  exit /b 1
)

where py >nul 2>&1 && (set PY=py -3) || (set PY=python)
if not exist .venv (
  echo First run: setting up, this takes a minute...
  %PY% -m venv .venv || (echo Install Python 3.10+ from python.org first. & pause & exit /b 1)
  .venv\Scripts\python -m pip install --upgrade pip >nul
  .venv\Scripts\python -m pip install -r requirements.txt || (pause & exit /b 1)
)

echo Starting the iPhone tunnel in a second window (leave it open)...
start "iPhone tunnel" .venv\Scripts\python -m pymobiledevice3 remote tunneld

timeout /t 5 >nul
.venv\Scripts\python server.py %*
pause
