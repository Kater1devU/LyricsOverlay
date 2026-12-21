@echo off
rem Xem thu o trinh phat goc man hinh bang du lieu gia. Tu nap lai moi khi ban luu corner.ui / corner.qss.
cd /d "%~dp0"
echo Dang mo o xem thu o goc tren trai man hinh. Ctrl+C de dong.
py -3.12 preview_corner.py
if errorlevel 1 pause
