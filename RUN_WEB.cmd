@echo off
cd /d "%~dp0"
start "" http://127.0.0.1:8765
python -m scppms.web --demo --db scppms.db --port 8765
pause
