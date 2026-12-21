@echo off
rem Xem thu giao dien trinh phat bang du lieu gia. Tu nap lai moi khi ban luu player.ui / player.qss / icon.
cd /d "%~dp0"
py -3.12 preview_ui.py
if errorlevel 1 pause
