@echo off
REM ===================================================================
REM  iService weekly meal booker (2026/11/24 ~ 2026/11/27)
REM
REM  Targets:
REM    11/24  Route 66??B(??)  12:00
REM    11/25  Route 66??          12:00
REM    11/26  D1F ??              12:00
REM    11/27  Route 66??B(??)  12:00
REM
REM  Double-click        = show gates + book whatever is open now
REM  --watch             = wait for the next gate(s) and book at 20:00
REM  --gates             = show gate times only
REM  --dry-run           = plan only, sends nothing
REM  --due               = only targets whose gate has opened
REM  --max-wait-min N    = with --watch, refuse to wait longer than N minutes
REM ===================================================================
setlocal EnableExtensions
chcp 65001 >nul 2>&1
title iService weekly meal booker
mode con: cols=110 lines=42 >nul 2>&1
color 0F

cd /d C:\work\iec_lunch

set UV_CACHE_DIR=C:\work\iec_lunch\.uv-cache
set UV_PYTHON_INSTALL_DIR=C:\work\iec_lunch\.uv-python
set TMP=C:\work\iec_lunch\.tmp
set TEMP=C:\work\iec_lunch\.tmp
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1

if not exist "%TMP%" mkdir "%TMP%"

echo.
echo  Weekly meal booker   args=[%*]
echo  Working dir: %CD%
echo.

"C:\Users\jackh\AppData\Local\hermes\bin\uv.exe" run book_week.py %*
set RC=%ERRORLEVEL%

echo.
echo  ============================================================
echo   Exit code : %RC%   (0=all done, 2=some still waiting)
echo  ============================================================
echo.
pause
endlocal
