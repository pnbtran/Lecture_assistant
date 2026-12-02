@echo off
setlocal
chcp 65001 >nul
title Kiem tra an toan - tro ly bai giang
if not defined RA_PYTHON set "RA_PYTHON=%~dp0..\runtime\python_env\Scripts\python.exe"
"%RA_PYTHON%" "%~dp0app\security_check.py"
echo.
pause
