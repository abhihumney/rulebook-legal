@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ========================================
echo   Rulebook - Starting Local Workspace
echo ========================================
echo.

where docker >nul 2>&1
if errorlevel 1 (
    echo Docker is not installed on this computer yet.
    echo Opening the Docker Desktop download page in your browser...
    start "" "https://www.docker.com/products/docker-desktop/"
    echo.
    echo Install Docker Desktop, open it once, then double-click Start-Rulebook.bat again.
    pause
    exit /b 1
)

docker info >nul 2>&1
if errorlevel 1 (
    echo Docker is installed but not running yet. Attempting to start Docker Desktop...
    if exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" (
        start "" "%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
    ) else (
        echo Please open Docker Desktop manually, wait until it is running, then run Start-Rulebook.bat again.
        pause
        exit /b 1
    )

    set "DOCKER_READY=0"
    for /l %%i in (1,1,60) do (
        docker info >nul 2>&1
        if not errorlevel 1 (
            set "DOCKER_READY=1"
            goto :docker_up
        )
        timeout /t 2 /nobreak >nul
    )
    :docker_up
    if "!DOCKER_READY!"=="0" (
        echo Docker Desktop did not finish starting within 2 minutes.
        echo Wait until Docker Desktop shows Running, then try again.
        pause
        exit /b 1
    )
)

echo Building and starting Rulebook containers (no .env file editing needed)...
docker compose up --build -d
if errorlevel 1 (
    echo Failed to start Rulebook containers. Check the error message above.
    pause
    exit /b 1
)

echo Waiting for Rulebook API (http://127.0.0.1:8000/healthz)...
set "API_READY=0"
for /l %%i in (1,1,60) do (
    curl.exe -fsS "http://127.0.0.1:8000/healthz" >nul 2>&1
    if not errorlevel 1 (
        set "API_READY=1"
        goto :api_up
    )
    powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 'http://127.0.0.1:8000/healthz'; if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 400) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
    if not errorlevel 1 (
        set "API_READY=1"
        goto :api_up
    )
    timeout /t 2 /nobreak >nul
)
:api_up
if "!API_READY!"=="0" (
    echo Rulebook API did not respond in time. Run "docker compose logs api" to inspect.
    pause
    exit /b 1
)

echo Waiting for Rulebook Web UI (http://127.0.0.1:3000)...
set "WEB_READY=0"
for /l %%i in (1,1,60) do (
    curl.exe -fsSL -o nul "http://127.0.0.1:3000" >nul 2>&1
    if not errorlevel 1 (
        set "WEB_READY=1"
        goto :web_up
    )
    powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 'http://127.0.0.1:3000'; if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 400) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
    if not errorlevel 1 (
        set "WEB_READY=1"
        goto :web_up
    )
    timeout /t 2 /nobreak >nul
)
:web_up
if "!WEB_READY!"=="0" (
    echo Rulebook Web UI did not respond in time. Run "docker compose logs web" to inspect.
    pause
    exit /b 1
)

echo.
echo Rulebook is running at http://localhost:3000
echo On your first visit, connect your AI model right in the browser (no .env editing needed).
echo When you are done, double-click Stop-Rulebook.bat to shut it down cleanly.
echo.
start "" "http://localhost:3000"
pause
