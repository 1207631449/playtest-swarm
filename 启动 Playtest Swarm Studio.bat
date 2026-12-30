@echo off
cd /d "%~dp0"
set "PYTHONPATH=%~dp0src"
python -m playtest_swarm studio
if errorlevel 1 pause
