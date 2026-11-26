@echo off
cd /d "%~dp0.."
if exist "%LOCALAPPDATA%\Python\bin\python.exe" (
  "%LOCALAPPDATA%\Python\bin\python.exe" -m character_rig_editor %*
) else (
  py -m character_rig_editor %*
)
if errorlevel 1 pause
