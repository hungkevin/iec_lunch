@echo off
REM ===================================================================
REM  iService lunch shooter launcher
REM  Target: Route 66 limited hidden lunch box 12:00 (2026/11/20)
REM
REM  Double-click  = live fire (19:45 login / 19:50 browser / 19:59:59 burst)
REM  Arguments:
REM     --check-now   rehearse immediately (no waiting, no booking)
REM     --dry-run     full run but stop before firing
REM ===================================================================
setlocal EnableExtensions
chcp 65001 >nul 2>&1
title iService lunch shooter - Route 66 hidden box 12:00
mode con: cols=110 lines=42 >nul 2>&1
color 0F

cd /d C:\work\iec_lunch

set UV_CACHE_DIR=C:\work\iec_lunch\.uv-cache
set UV_PYTHON_INSTALL_DIR=C:\work\iec_lunch\.uv-python
set TMP=C:\work\iec_lunch\.tmp
set TEMP=C:\work\iec_lunch\.tmp
set PLAYWRIGHT_BROWSERS_PATH=C:\Users\jackh\AppData\Local\ms-playwright
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1

if not exist "%TMP%" mkdir "%TMP%"

echo.
echo  Starting shooter   args=[%*]
echo  Working dir: %CD%
echo.

"C:\Users\jackh\AppData\Local\hermes\bin\uv.exe" run shooter_1120.py %*
set RC=%ERRORLEVEL%

echo.
echo  ============================================================
echo   Exit code : %RC%
echo   Log file  : %CD%\shooter_1120.log
echo   Result    : %CD%\shooter_result.json
echo  ============================================================
echo.
pause
endlocal
