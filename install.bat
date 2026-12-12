@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
pushd "%~dp0" || exit /b 1
echo Soul Link - Installation im Projektordner .venv
echo Das Herunterladen der Python-Pakete benötigt eine Internetverbindung.
if exist ".venv\Scripts\python.exe" goto dependencies
py -3.12 -V >nul 2>nul
if errorlevel 1 goto pythonpath
py -3.12 -m venv ".venv" || goto failure
goto dependencies

:pythonpath
python -c "import sys; sys.exit(sys.version_info[:2] != (3,12))" >nul 2>nul || goto missing
python -m venv ".venv" || goto failure

:dependencies
".venv\Scripts\python.exe" -c "import sys; sys.exit(sys.version_info[:2] != (3,12))" || goto wrongenv
".venv\Scripts\python.exe" -m pip install -r app\requirements.txt || goto failure
".venv\Scripts\python.exe" -m pip check || goto failure
".venv\Scripts\python.exe" -c "import fastapi, pydantic, sqlite3, uvicorn; from hashlib import scrypt" || goto failure
echo.
echo Fertig. Mit start_dashboard.bat lokal starten.
pause
popd
exit /b 0

:missing
echo Python 3.12 fehlt. Bitte Python 3.12 mit dem Windows-Launcher installieren.
goto failure

:wrongenv
echo Die vorhandene .venv verwendet kein funktionsfähiges Python 3.12.
echo Den Ordner .venv sichern und umbenennen, danach install.bat erneut starten.

:failure
echo Installation fehlgeschlagen. Bitte die Meldung oben prüfen.
pause
popd
exit /b 1
