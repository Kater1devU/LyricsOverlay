@echo off
rem Xem thu cua so Cai dat. Tu nap lai moi khi ban luu ui\settings.qss hoac doi icon trong ui\settings_assets.
cd /d "%~dp0"
echo Dang mo cua so xem thu Cai dat. Ctrl+C de dong.
py -3.12 preview_settings.py
if errorlevel 1 pause
