@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows.ps1" chat %1
echo.
pause
