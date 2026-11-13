@echo off
rem ===========================================================================
rem  CES API automation, regression suite.  Fallback entry point.
rem
rem  Use this when the exe is blocked by SmartScreen or by antivirus.
rem  It does exactly the same thing as the exe:
rem      self-check, snapshot, run tests, clean up data, open report
rem
rem  Two rules for keeping this file working. Both have been broken once.
rem
rem  1. Keep it pure ASCII. cmd.exe reads .bat files using the OEM codepage
rem     (GBK on Chinese Windows), so UTF-8 Chinese here gets mis-decoded and
rem     the mangled bytes are then parsed as commands, wrecking the script.
rem     All Chinese output comes from the Python launcher below. that one runs
rem     with UTF-8 forced on and has no such problem.
rem
rem  2. No shell metacharacters in any rem line: no greater-than, less-than,
rem     pipe, ampersand, caret or percent sign. cmd still performs redirection
rem     and variable expansion inside rem lines. This file once used
rem     "self-check -> snapshot -> run" in a comment, and the lonely
rem     greater-than sign silently redirected the line into a file.
rem ===========================================================================

setlocal
cd /d "%~dp0"

set "APP_DIR=%~dp0"
if "%APP_DIR:~-1%"=="\" set "APP_DIR=%APP_DIR:~0,-1%"

if not exist "%APP_DIR%\_runtime\python.exe" (
    echo [x] Missing runtime: _runtime\python.exe
    echo     The archive is incomplete. Please extract the whole zip again.
    pause
    exit /b 2
)
if not exist "%APP_DIR%\launcher.py" (
    echo [x] Missing launcher.py
    echo     The archive is incomplete. Please extract the whole zip again.
    pause
    exit /b 2
)

rem ---- Same environment the exe injects for its child processes ----
set "CESAUTO_CONFIG_PATH=%APP_DIR%\config.ini"
set "JAVA_HOME=%APP_DIR%\_jre"
set "PATH=%APP_DIR%\_jre\bin;%APP_DIR%\_tools\allure-2.18.1\bin;%PATH%"
set "CES_CLEANUP_LEDGER=%APP_DIR%\reports\cleanup-ledger.jsonl"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONNOUSERSITE=1"
set "PYTHONWARNINGS=ignore::urllib3.exceptions.InsecureRequestWarning"

"%APP_DIR%\_runtime\python.exe" "%APP_DIR%\launcher.py"
set "RC=%ERRORLEVEL%"

endlocal & exit /b %RC%
