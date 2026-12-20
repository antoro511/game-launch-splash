@echo off
rem Remove the autostart shortcut (does not touch the program itself).
powershell -NoProfile -ExecutionPolicy Bypass -Command "$lnk=Join-Path ([Environment]::GetFolderPath('Startup')) 'GameLaunchSplash.lnk'; if (Test-Path $lnk) { Remove-Item $lnk; Write-Host 'Autostart removed' } else { Write-Host 'No autostart shortcut found' }"
pause
