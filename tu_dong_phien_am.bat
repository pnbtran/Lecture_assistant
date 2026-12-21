@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "OLLAMA_NO_CLOUD=1"
set "OLLAMA_HOST=127.0.0.1:11434"
set "OLLAMA_ORIGINS="
chcp 65001 >nul
if not defined RA_PYTHON set "RA_PYTHON=%~dp0..\runtime\python_env\Scripts\python.exe"
if not defined RA_OLLAMA set "RA_OLLAMA=%~dp0..\Ollama\ollama.exe"
title Tu phien am ghi am moi (dong cua so nay de dung)
cd /d "%~dp0app"
set "OLLAMA_FLASH_ATTENTION=1"
set "OLLAMA_KV_CACHE_TYPE=q8_0"
set "OLLAMA_MAX_LOADED_MODELS=2"
tasklist /FI "IMAGENAME eq ollama.exe" 2>nul | find /I "ollama.exe" >nul
if errorlevel 1 (
  if exist "%RA_OLLAMA%" (start "" /min "%RA_OLLAMA%" serve) else (start "" /min ollama serve)
  timeout /t 3 >nul
)
rem Tha file ghi am vao data\lectures\<mon>\ -> chep xong ~2 phut se tu phien am, tom tat, cap nhat chi muc.
rem (Khi web tro ly dang mo va o "tu xu ly ghi am moi" duoc bat thi KHONG can file nay.)
"%RA_PYTHON%" watch.py %*
pause
