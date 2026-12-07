@echo off
cd /d "%~dp0"
set "PY=python"

%PY% --version >nul 2>&1
if errorlevel 1 (
  echo Python tapilmadi, avtomatik qurulur. Bir az gozle...
  winget install -e --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements
  set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)

"%PY%" --version >nul 2>&1
if errorlevel 1 (
  echo.
  echo Python quruldu, amma bu pencerede taninmadi.
  echo Bu pencereni bagla ve build.bat-a yeniden iki defe klik et.
  pause
  exit /b
)

echo Mesencer.exe duzeldilir, 1-2 deqiqe cekir...
"%PY%" -m pip install pyinstaller websocket-client
"%PY%" -m PyInstaller --onefile --windowed --name Mesencer messenger.py

if not exist "dist\Mesencer.exe" (
  echo.
  echo Xeta oldu, Mesencer.exe yaranmadi.
  pause
  exit /b
)

copy /y "dist\Mesencer.exe" "%USERPROFILE%\Desktop\Mesencer.exe" >nul
echo.
echo HAZIRDIR! Mesencer.exe masaustundedir. Ikonuna basib ac.
pause
