@echo off
rem Create a Startup-folder shortcut so the cover runs at logon.
rem Prefers GameLaunchSplash.exe, falls back to pythonw.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$dir=(Get-Location).Path; $startup=[Environment]::GetFolderPath('Startup'); $lnk=Join-Path $startup 'GameLaunchSplash.lnk'; $exe=Join-Path $dir 'GameLaunchSplash.exe'; $ws=New-Object -ComObject WScript.Shell; $s=$ws.CreateShortcut($lnk); if (Test-Path $exe) { $s.TargetPath=$exe } else { $py=(Get-Command pythonw -ErrorAction SilentlyContinue).Source; if (-not $py) { Write-Host 'No GameLaunchSplash.exe and no pythonw found'; exit 1 }; $s.TargetPath=$py; $s.Arguments='\"'+(Join-Path $dir 'splash.py')+'\"' }; $s.WorkingDirectory=$dir; $s.Save(); Write-Host ('Autostart shortcut created: '+$lnk)"
pause
