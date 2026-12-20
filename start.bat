@echo off
setlocal
pushd "%~dp0"

if not exist "runtime\python\python.exe" goto fallback
set "PY=runtime\python\python.exe"
goto run

:fallback
where python >nul 2>nul
if errorlevel 1 goto nopython
set "PY=python"
goto run

:nopython
echo [ERROR] Python runtime not found.
echo Expected: runtime\python\python.exe (or install Python 3.10+)
echo.
pause
popd
exit /b 1

:run
title Color Digital Life
echo Starting Color Digital Life ...
"%PY%" app.py %*
if errorlevel 1 (
    echo.
    echo Failed to start. See data\logs\system.log for details.
    pause
)
popd
endlocal
