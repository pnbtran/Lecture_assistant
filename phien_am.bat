@echo off
setlocal EnableExtensions DisableDelayedExpansion
rem Doc danh sach file trong ngoac kep + mo rong tre: ky tu & | < > trong ten file khong bi chay thanh lenh
set "RA_ARGS=%*"
chcp 65001 >nul
if not defined RA_PYTHON set "RA_PYTHON=%~dp0..\runtime\python_env\Scripts\python.exe"
if not defined RA_OLLAMA set "RA_OLLAMA=%~dp0..\runtime\ollama\ollama.exe"
if not exist "%RA_OLLAMA%" if exist "%~dp0..\Ollama\ollama.exe" set "RA_OLLAMA=%~dp0..\Ollama\ollama.exe"
title Phien am bai giang (dong cua so nay de dung)
if "%~1"=="" (
  echo Keo tha 1 hoac nhieu file ghi am ^(hoac ca thu muc^) vao file phien_am.bat nay.
  pause
  exit /b
)
cd /d "%~dp0app"
rem Bat may chu Ollama neu chua chay (flash attention + KV cache 8-bit)
set "OLLAMA_FLASH_ATTENTION=1"
set "OLLAMA_KV_CACHE_TYPE=q8_0"
rem 2 model cung luc: bge-m3 (CPU, tim kiem) + Qwen (GPU) -> khong phai nap lai Qwen moi cau hoi
set "OLLAMA_MAX_LOADED_MODELS=2"
tasklist /FI "IMAGENAME eq ollama.exe" 2>nul | find /I "ollama.exe" >nul
if errorlevel 1 (
  if exist "%RA_OLLAMA%" (start "" /min "%RA_OLLAMA%" serve) else (start "" /min ollama serve)
  timeout /t 3 >nul
)
setlocal EnableDelayedExpansion
"%RA_PYTHON%" lecture_tool.py !RA_ARGS! --lang vi --llm ollama
endlocal
echo.
echo Xong. Ket qua nam trong %~dp0data\lecture_out\  (mo file .report.md)
pause
