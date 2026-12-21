@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "OLLAMA_NO_CLOUD=1"
set "OLLAMA_HOST=127.0.0.1:11434"
set "OLLAMA_ORIGINS="
chcp 65001 >nul
if not defined RA_PYTHON set "RA_PYTHON=%~dp0..\runtime\python_env\Scripts\python.exe"
if not defined RA_OLLAMA set "RA_OLLAMA=%~dp0..\Ollama\ollama.exe"
title Tao bo on thi
cd /d "%~dp0app"
set "OLLAMA_FLASH_ATTENTION=1"
set "OLLAMA_KV_CACHE_TYPE=q8_0"
tasklist /FI "IMAGENAME eq ollama.exe" 2>nul | find /I "ollama.exe" >nul
if errorlevel 1 (
  if exist "%RA_OLLAMA%" (start "" /min "%RA_OLLAMA%" serve) else (start "" /min ollama serve)
  timeout /t 3 >nul
)
set "MON=%~1"
if "%MON%"=="" set /p "MON=Ten thu muc mon (vd: динамика): "
"%RA_PYTHON%" exam.py "%MON%"
echo.
echo Ket qua: %~dp0data\exam\  (file _on_thi.html mo duoc tren dien thoai)
pause
