@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Starting Instagram Video Downloader on http://127.0.0.1:3001
start "" http://127.0.0.1:3001
python main.py
pause
