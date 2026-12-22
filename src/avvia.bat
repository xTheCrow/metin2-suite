@echo off
rem Metin2 Suite: avvio. Usa il Python scelto da installa.bat (python.txt), altrimenti quello nel PATH.
cd /d "%~dp0"
set "PYEXE="
set "PYW="
if exist "python.txt" set /p PYEXE=<"python.txt"
if defined PYEXE set "PYW=%PYEXE:python.exe=pythonw.exe%"
if defined PYW if exist "%PYW%" goto avvia
set "PYW="
where pythonw >nul 2>nul
if %errorlevel%==0 set "PYW=pythonw"
if defined PYW goto avvia
where pyw >nul 2>nul
if %errorlevel%==0 set "PYW=pyw"
if defined PYW goto avvia
echo Python non trovato. Esegui prima installa.bat
pause
exit /b 1
:avvia
start "" "%PYW%" suite.py
