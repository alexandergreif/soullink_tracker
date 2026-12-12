@echo off
setlocal
cd /d "%~dp0"
echo Soul Link - Run wechseln
where py >nul 2>nul
if errorlevel 1 goto python
py -3 -X utf8 tracker.py --wechsel
goto done
:python
where python >nul 2>nul
if errorlevel 1 goto missing
python -X utf8 tracker.py --wechsel
goto done
:missing
echo Python 3.10 oder neuer fehlt. Bitte zuerst Python mit PATH-Unterstuetzung installieren.
:done
pause
