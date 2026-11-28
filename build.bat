@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3.11 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
python -m pytest -q
if errorlevel 1 exit /b 1
python -m PyInstaller --noconfirm --clean FunkRecoder.spec
if errorlevel 1 exit /b 1
echo.
echo Fertig: dist\FunkRecoder.exe
echo Das Whisper-Modell wird beim ersten Start in den Benutzer-Cache geladen.
endlocal
