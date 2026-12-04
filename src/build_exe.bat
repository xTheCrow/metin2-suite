@echo off
rem Crea dist\Metin2Suite\Metin2Suite.exe (cartella da copiare dove vuoi; non serve Python sul PC di destinazione)
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller -r requirements.txt
python -m PyInstaller --noconfirm --clean --windowed --onedir --name Metin2Suite ^
 --paths okey --paths yutnori --paths pesca --paths alerts ^
 --hidden-import okey_overlay --hidden-import okey_engine --hidden-import okey_partita --hidden-import okey_vision ^
 --hidden-import yutnori_overlay --hidden-import engine --hidden-import stats --hidden-import vision ^
 --hidden-import pesca_helper --hidden-import pesca_engine --hidden-import pesca_vision --hidden-import pesca_partita --hidden-import alerts_web --hidden-import webview --hidden-import pystray._win32 ^
 --add-data "okey\assets;assets" --add-data "yutnori\assets;assets" --add-data "pesca\assets;assets" ^
 --add-data "pesca\pezzi.json;." --add-data "pesca\primo_turno.json;." ^
 suite.py
echo.
echo Fatto: dist\Metin2Suite\Metin2Suite.exe
pause
