@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
  start "" pythonw suite.py
) else (
  where py >nul 2>nul
  if %errorlevel%==0 (
    start "" pyw suite.py
  ) else (
    echo Python non trovato. Esegui prima installa.bat
    pause
  )
)
