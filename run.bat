@echo off
rem Start the resident cover program (no console window).
rem Requires Python 3; Pillow optional (JPEG artwork).
cd /d "%~dp0"
where pythonw >nul 2>nul
if %errorlevel%==0 (
  start "" pythonw splash.py
) else (
  where pyw >nul 2>nul
  if %errorlevel%==0 (
    start "" pyw splash.py
  ) else (
    echo Python not found. Install Python 3 from python.org,
    echo or package an exe with build_exe.bat.
    pause
  )
)
