@echo off
setlocal
set "APP_DIR=%~dp0"
set "LLM_DIR=%APP_DIR%runtime\llama-server"
set "MODEL_PRESET=%APP_DIR%models\Llama\vision.ini"
if exist "%APP_DIR%launcher.local.cmd" call "%APP_DIR%launcher.local.cmd"
if not exist "%APP_DIR%venv\Scripts\python.exe" goto :failed
if not exist "%APP_DIR%frontend\node_modules\.bin\vite.cmd" goto :failed
curl.exe -fsS --max-time 2 http://127.0.0.1:8082/v1/models >nul 2>&1
if errorlevel 1 (
    if not exist "%LLM_DIR%\llama-server.exe" goto :failed
    if not exist "%MODEL_PRESET%" goto :failed
    start "Qualtrack llama.cpp" /D "%LLM_DIR%" "%LLM_DIR%\llama-server.exe" --models-preset "%MODEL_PRESET%" --models-max 1 --host 0.0.0.0 --port 8082
)
curl.exe -fsS --max-time 2 http://127.0.0.1:8001/api/health >nul 2>&1
if errorlevel 1 start "Qualtrack Backend" /D "%APP_DIR%backend" "%APP_DIR%venv\Scripts\python.exe" -m uvicorn main:app --reload --host 0.0.0.0 --port 8001
for /l %%I in (1,1,60) do (
    curl.exe -fsS --max-time 2 http://127.0.0.1:8001/api/health >nul 2>&1 && goto :frontend
    timeout /t 1 /nobreak >nul
)
goto :failed
:frontend
curl.exe -fsS --max-time 2 http://127.0.0.1:5174/api/health >nul 2>&1
if not errorlevel 1 (
    start "" http://127.0.0.1:5174/
    exit /b 0
)
start "Qualtrack Frontend" /D "%APP_DIR%frontend" cmd /k "npm run dev -- --open /"
exit /b 0
:failed
echo Qualtrack startup failed. See README.md and backend console.
pause
exit /b 1
