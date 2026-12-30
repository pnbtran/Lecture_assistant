@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "OLLAMA_NO_CLOUD=1"
set "OLLAMA_HOST=127.0.0.1:11434"
set "OLLAMA_ORIGINS="
chcp 65001 >nul
if not defined RA_PYTHON set "RA_PYTHON=%~dp0..\runtime\python_env\Scripts\python.exe"
title Do chat luong phien am (dong cua so nay de dung)
cd /d "%~dp0app"
rem 1) Do am luong cac bai cu (chi CPU). 2) Do cac cau hinh Whisper tren cac ca trong data\eval\asr (dung GPU).
rem Dong web tro ly truoc khi chay de du bo nho GPU. Khong gui gi ra ngoai, khong sua ban phien am.
"%RA_PYTHON%" integrity.py
echo.
"%RA_PYTHON%" asr_eval.py list
echo.
"%RA_PYTHON%" asr_eval.py run %*
pause
