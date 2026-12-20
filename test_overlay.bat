@echo off
rem Show the cover for the first configured game for 5 seconds.
cd /d "%~dp0"
python splash.py --test
pause
