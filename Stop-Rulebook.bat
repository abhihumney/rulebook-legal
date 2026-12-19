@echo off
cd /d "%~dp0"

echo Stopping Rulebook containers (your Playbook, reviews, and AI settings are preserved)...
docker compose down

echo.
echo Rulebook is stopped. Double-click Start-Rulebook.bat anytime to start it again.
pause
