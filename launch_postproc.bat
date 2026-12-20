@echo off
setlocal

echo ============================================
echo  COSMA DeltaT-Xi Post-Processing Launcher
echo ============================================
echo.

:: Check Python is available
where python >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Python not found in PATH.
    echo Please install Python 3.10+ from https://www.python.org
    pause
    exit /b 1
)

:: Show Python version
for /f "tokens=*" %%i in ('python --version 2^>^&1') do set PYVER=%%i
echo Found: %PYVER%

:: Create venv if it doesn't exist
if not exist "venv\Scripts\activate.bat" (
    echo.
    echo Creating virtual environment...
    python -m venv venv
    if %errorlevel% neq 0 (
        echo ERROR: Failed to create virtual environment.
        pause
        exit /b 1
    )
    echo Virtual environment created.
)

:: Activate venv
call venv\Scripts\activate.bat

:: Install/update dependencies
echo.
echo Checking dependencies...
pip install -q -r requirements-windows.txt
if %errorlevel% neq 0 (
    echo ERROR: Failed to install dependencies.
    pause
    exit /b 1
)
echo Dependencies OK.

:: Launch the post-processing GUI
echo.
echo Launching Post-Processing GUI...
echo.
python -m cosma.postproc

:: Deactivate on exit
deactivate 2>nul
endlocal
