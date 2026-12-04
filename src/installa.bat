@echo off
cd /d "%~dp0"
echo === Metin2 Suite: installazione ===
where python >nul 2>nul
if %errorlevel% neq 0 (
  echo Python non trovato: lo installo con winget...
  winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
  echo.
  echo Python installato. CHIUDI questa finestra e riapri installa.bat per continuare.
  pause
  exit /b
)
python -m pip install --upgrade -r requirements.txt
echo.
echo Fatto. Avvia il programma con avvia.bat
pause
