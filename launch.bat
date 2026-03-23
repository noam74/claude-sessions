@echo off
pushd "%~dp0"
echo [Claude Sessions] Checking for updates...
python update.py
python -c "import winpty" 2>nul || python -m pip install pywinpty 2>nul
python -c "import websockets" 2>nul || python -m pip install websockets 2>nul
python extract-sessions.py
start "" /B pythonw server.py
start "" chrome --app=http://localhost:18924 --new-window
