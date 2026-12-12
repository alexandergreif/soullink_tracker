@echo off
setlocal
pushd "%~dp0" || exit /b 1
call start_dashboard.bat --private-ip
set "result=%errorlevel%"
popd
exit /b %result%
