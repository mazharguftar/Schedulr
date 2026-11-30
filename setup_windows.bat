@echo off
cd /d "%~dp0"
py -3.12 launch.py --setup
if errorlevel 1 pause
