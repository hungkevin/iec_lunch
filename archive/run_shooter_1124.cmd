@echo off
REM ===================================================================
REM  [ARCHIVED 2026/11/24] iService lunch shooter launcher (11/24)
REM  Target: 2026/11/24 12:00  rid=179575  (Route 66 self-service B)
REM  Mission COMPLETED on 2026/11/20 - kept for reference only.
REM
REM  Double-click  = live fire (19:45 login / 19:50 browser / 20:00 burst)
REM  Arguments:
REM     --check-now   rehearse immediately (no waiting, no booking)
REM     --dry-run     full run but stop before firing
REM  All paths are derived from this launcher's own folder (%~dp0 = archive).
REM  Uses the system-installed uv and its default cache
REM  (cache: %LOCALAPPDATA%\uv\cache, python: %APPDATA%\uv\python).
REM  Runtime: project env (.venv) pinned by pyproject.toml + uv.lock (playwright==1.65.2).
REM ===================================================================
setlocal EnableExtensions
chcp 65001 >nul 2>&1
title iService lunch shooter - R66 self-service B 12:00 (11/24) [ARCHIVED]
mode con: cols=110 lines=42 >nul 2>&1
color 0F

pushd "%~dp0.."
set "ROOT=%CD%\"

if exist "%LOCALAPPDATA%\ms-playwright" set "PLAYWRIGHT_BROWSERS_PATH=%LOCALAPPDATA%\ms-playwright"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1

set "UV_EXE=%LOCALAPPDATA%\hermes\bin\uv.exe"
if not exist "%UV_EXE%" set "UV_EXE=uv"

echo.
echo  Starting shooter (11/24) [ARCHIVED]   args=[%*]
echo  Working dir: %CD%
echo.

"%UV_EXE%" run archive\shooter_1124.py %*
set RC=%ERRORLEVEL%

echo.
echo  ============================================================
echo   Exit code : %RC%
echo   Log file  : %ROOT%data\logs\shooter_1124.log
echo   Result    : %ROOT%data\results\shooter_1124_result.json
echo  ============================================================
echo.
pause
popd
endlocal
