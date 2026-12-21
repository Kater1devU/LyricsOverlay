@echo off
cd /d "%~dp0"
echo === Phien ban Python (dung 3.12) ===
py -3.12 --version
echo.
echo === Kiem tra thu vien ===
py -3.12 -c "import PySide6; print('PySide6 OK')"
py -3.12 -c "import winsdk; print('winsdk OK')"
py -3.12 -c "import keyboard; print('keyboard OK')"
echo.
echo === Chay app (loi se hien ben duoi) ===
py -3.12 main.py
echo.
echo === App da dung ===
pause
