@echo off
rem Mo giao dien trinh phat bang Qt Designer (keo tha). Luu bang Ctrl+S.
cd /d "%~dp0"
py -3.12 -c "import sys; sys.argv=['designer', r'ui\player.ui']; from PySide6.scripts.pyside_tool import designer; designer()"
if errorlevel 1 (
  echo.
  echo Khong mo duoc Qt Designer. Hay chay cai_dat.bat truoc ^(can PySide6 cho Python 3.12^).
  pause
)
