@echo off
rem Mo giao dien o trinh phat goc man hinh (ui\corner.ui) bang Qt Designer (keo tha). Luu bang Ctrl+S.
cd /d "%~dp0"
echo Dang mo Qt Designer, xin cho (lan dau co the mat 10-60 giay)...
py -3.12 -c "import sys; sys.argv=['designer', r'ui\corner.ui']; from PySide6.scripts.pyside_tool import designer; designer()"
if errorlevel 1 (
  echo.
  echo Khong mo duoc Qt Designer. Hay chay cai_dat.bat truoc ^(can PySide6 cho Python 3.12^).
  pause
)
