@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0rebuild.ps1"
set "CODE=%ERRORLEVEL%"
echo.
if "%CODE%"=="0" (echo Build succeeded.) else (echo Build failed. See messages above.)
pause
exit /b %CODE%
