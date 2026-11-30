@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>&1
if errorlevel 1 goto python_command
py -3.12 -c "import sys" >nul 2>&1
if not errorlevel 1 goto python312
py -3.11 -c "import sys" >nul 2>&1
if not errorlevel 1 goto python311
py -3.10 -c "import sys" >nul 2>&1
if not errorlevel 1 goto python310
echo Python 3.10, 3.11, ya 3.12 nahi mila.
echo 64-bit Python install karein, phir dobara try karein.
goto finished
:python312
py -3.12 launch.py
goto finished
:python311
py -3.11 launch.py
goto finished
:python310
py -3.10 launch.py
goto finished
:python_command
where python >nul 2>&1
if errorlevel 1 (
  echo Python nahi mila. 64-bit Python 3.10, 3.11, ya 3.12 install karein.
  goto finished
)
python launch.py
:finished
echo.
echo App band ho gayi. Upar diya gaya error dekhein.
pause
endlocal
