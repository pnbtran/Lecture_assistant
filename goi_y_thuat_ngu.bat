@echo off
setlocal
chcp 65001 >nul
if not defined RA_PYTHON set "RA_PYTHON=%~dp0..\runtime\python_env\Scripts\python.exe"
cd /d "%~dp0app"
if /I "%~1"=="accept" (
  "%RA_PYTHON%" terms.py accept %2
  pause
  exit /b
)
rem Lap goi y tu Whisper nghe sai cho moi mon -> data\glossary\<mon>.goi_y.txt
"%RA_PYTHON%" terms.py suggest
echo.
echo Mo file data\glossary\^<mon^>.goi_y.txt, doi "?" thanh "+" o dong DUNG, roi chay trong PowerShell:
echo   .\goi_y_thuat_ngu.bat accept ^<mon^>      (hoac tu chep dong sang ^<mon^>.txt, bo dau +)
pause
