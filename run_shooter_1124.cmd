@echo off
REM ===================================================================
REM  iService lunch shooter launcher (11/24 Route 66自助B(單主) 12:00)
REM  Target: 2026/11/24 12:00  rid=179575
REM  Fire today (2026/11/20) at 20:00:00
REM
REM  Double-click  = live fire (19:45 login / 19:50 browser / 20:00 burst)
REM  Arguments:
REM     --check-now   rehearse immediately (no waiting, no booking)
REM     --dry-run     full run but stop before firing
REM ===================================================================
setlocal EnableExtensions
chcp 65001 >nul 2>&1
title iService lunch shooter - Route 66自助B(單主) 12:00 (11/24)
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
echo  Starting shooter (11/24)   args=[%*]
echo  Working dir: %CD%
echo.

"C:\Users\jackh\AppData\Local\hermes\bin\uv.exe" run shooter_1124.py %*
set RC=%ERRORLEVEL%

echo.
echo  ============================================================
echo   Exit code : %RC%
echo   Log file  : %CD%\shooter_1124.log
echo   Result    : %CD%\shooter_1124_result.json
echo  ============================================================
echo.
pause
endlocal
