#!/bin/bash
# Double-click to open the Umamusume advisor window (Mac). Linux: run it with bash.
cd "$(dirname "$0")"
if ! python3 -c "import tkinter, mss, PIL, numpy, rapidocr" 2>/dev/null; then
  echo "First run: installing the packages it needs. This takes a minute..."
  python3 -m pip install -r requirements.txt || { echo "Install failed."; read -r; exit 1; }
fi
python3 uma_gui.py
