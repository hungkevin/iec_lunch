@echo off
REM ===================================================================
REM  iService lunch shooter launcher (2026/11/20 mission - historical)
REM  Target: Route 66 limited hidden lunch box 12:00 (2026/11/20)
REM
REM  Double-click  = live fire (19:45 login / 19:50 browser / 19:59:59 burst)
REM  Arguments:
REM     --check-now   rehearse immediately (no waiting, no booking)
REM     --dry-run     full run but stop before firing
REM  All paths are derived from this launcher's own folder (%~dp0).
REM  Uses the system-installed uv and its default cache
REM  (cache: %LOCALAPPDATA%\uv\cache, python: %APPDATA%\uv\python).
REM  Runtime: project env (.venv) pinned by pyproject.toml + uv.lock (playwright==1.65.2).
REM ===================================================================
setlocal EnableExtensions
chcp 65001 >nul 2>&1
title iService lunch shooter - Route 66 hidden box 12:00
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
echo  Starting shooter   args=[%*]
echo  Working dir: %CD%
echo.

"%UV_EXE%" run src\shooter_1120.py %*
set RC=%ERRORLEVEL%

echo.
echo  ============================================================
echo   Exit code : %RC%
echo   Log file  : %ROOT%data\logs\shooter_1120.log
echo   Result    : %ROOT%data\results\shooter_result.json
echo  ============================================================
echo.
pause
popd
endlocal
