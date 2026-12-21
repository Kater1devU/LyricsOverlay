@echo off
cd /d "%~dp0"
py -3.12 --version >nul 2>&1
if errorlevel 1 (
  echo CHUA CO Python 3.12. Hay cai tai: https://www.python.org/downloads/release/python-3129/
  echo Chon "Windows installer (64-bit)", nho tick "Add python.exe to PATH".
  echo Sau do chay lai file nay.
  pause
  exit /b 1
)
py -3.12 -m pip install --upgrade pip
py -3.12 -m pip install -r requirements.txt
echo.
echo Xong. Bam chay_debug.bat de chay thu.
pause
