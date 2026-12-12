@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
pushd "%~dp0" || exit /b 1
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" app\run_dashboard.py --open %*
) else if exist "app\venv\Scripts\python.exe" (
    "app\venv\Scripts\python.exe" app\run_dashboard.py --open %*
) else (
    where py >nul 2>nul
    if errorlevel 1 (
        python app\run_dashboard.py --open %*
    ) else (
        py -3.12 app\run_dashboard.py --open %*
    )
)
if errorlevel 1 (
    echo.
    echo Start fehlgeschlagen. Falls Pakete fehlen, zuerst install.bat ausführen.
    echo Hinweise zu Python und Zugang stehen in app\README.md.
    pause
    popd
    exit /b 1
)
popd
exit /b 0
