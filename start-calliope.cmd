@echo off
rem Double-click to start the Calliope web app; it opens in the browser (UX-1).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\serve\start.ps1" %*
if errorlevel 1 pause
