@echo off
REM ===================================================================
REM  iService weekly meal booker  (runs src\book_week.py)
REM
REM  Double-click        = show gates + book whatever is open now
REM  --watch             = wait for the next gate(s) and book at 20:00
REM  --gates             = show gate times only
REM  --dry-run           = plan only, sends nothing
REM  --due               = only targets whose gate has opened
REM  --max-wait-min N    = with --watch, refuse to wait longer than N minutes
REM  All paths are derived from this launcher's own folder (%~dp0).
REM  Uses the system-installed uv and its default cache
REM  (cache: %LOCALAPPDATA%\uv\cache, python: %APPDATA%\uv\python).
REM  Runtime: project env (.venv) pinned by pyproject.toml + uv.lock (playwright==1.65.2).
REM ===================================================================
setlocal EnableExtensions
chcp 65001 >nul 2>&1
title iService weekly meal booker
mode con: cols=110 lines=42 >nul 2>&1
color 0F

pushd "%~dp0"
set "ROOT=%CD%\"

if exist "%LOCALAPPDATA%\ms-playwright" set "PLAYWRIGHT_BROWSERS_PATH=%LOCALAPPDATA%\ms-playwright"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1

set "UV_EXE=%LOCALAPPDATA%\hermes\bin\uv.exe"
if not exist "%UV_EXE%" set "UV_EXE=uv"

echo.
echo  Weekly meal booker   args=[%*]
echo  Working dir: %CD%
echo.

"%UV_EXE%" run src\book_week.py %*
set RC=%ERRORLEVEL%

echo.
echo  ============================================================
echo   Exit code : %RC%   (0=all done, 2=some still waiting)
echo  ============================================================
echo.
pause
popd
endlocal
