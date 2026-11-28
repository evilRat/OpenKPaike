@echo off
setlocal
set "APP_DIR=%~dp0"

where py >nul 2>nul
if not errorlevel 1 (
  start "" py -3 "%APP_DIR%app.py"
  exit /b 0
)

where python >nul 2>nul
if not errorlevel 1 (
  start "" python "%APP_DIR%app.py"
  exit /b 0
)

echo Python was not found.
pause
exit /b 1
