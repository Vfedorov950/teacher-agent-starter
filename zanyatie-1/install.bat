@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
set "INSTALL_CODE=%ERRORLEVEL%"
echo.
if not "%INSTALL_CODE%"=="0" echo Installation failed. See the message above.
if /I not "%~1"=="/nopause" pause
exit /b %INSTALL_CODE%
