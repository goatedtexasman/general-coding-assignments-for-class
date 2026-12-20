@echo off
rem Double-click to open the Umamusume advisor window.
cd /d "%~dp0"
where py >nul 2>nul && (set PY=py) || (set PY=python)
%PY% -c "import tkinter, mss, PIL, numpy, rapidocr" 2>nul || (
  echo First run: installing the packages it needs. This takes a minute...
  %PY% -m pip install -r requirements.txt || (echo Install failed. Is Python installed from python.org? & pause & exit /b 1)
)
start "" %PY%w uma_gui.py
