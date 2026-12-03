@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt
python -m playwright install chromium
python create_desktop_shortcut.py
start "" pythonw main.py
