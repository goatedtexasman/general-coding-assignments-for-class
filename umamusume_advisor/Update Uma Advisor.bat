@echo off
rem Double-click to update the advisor without opening it.
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py) || (set PY=python)
%PY% uma_update.py
pause
