@echo off
setlocal
set "PROJECT_DIR=%~dp0"
if not exist "%PROJECT_DIR%venv\Scripts\python.exe" (
    echo Qualtrack Python environment is missing. See README.md for setup.
    exit /b 1
)
"%PROJECT_DIR%venv\Scripts\python.exe" "%PROJECT_DIR%testing\run_tests.py" %*
exit /b %errorlevel%
