@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0atualiza_dados_pesados.ps1" %*
exit /b %ERRORLEVEL%
