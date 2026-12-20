@echo off
rem Package a single exe on Windows (no Python needed afterwards).
rem Output: dist\GameLaunchSplash.exe - copy it next to config.json.
cd /d "%~dp0"
python -m pip install --upgrade pyinstaller pillow
python -m PyInstaller --onefile --noconsole --name GameLaunchSplash splash.py
echo.
echo Done: dist\GameLaunchSplash.exe
echo Copy GameLaunchSplash.exe next to config.json and run it there.
pause
