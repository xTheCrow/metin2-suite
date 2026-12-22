@echo off
rem Metin2 Suite: installazione. Il lavoro lo fa installa.ps1 (cerca Python, se manca lo installa, poi le librerie).
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installa.ps1"
echo.
pause
