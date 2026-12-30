@echo off
chcp 65001 >nul
cd /d "%~dp0"

REM 인스타그램 구조 변경으로 추출 오류 재발 시 → 터미널에서 아래 실행 후 서버 재시작
echo [Notice] 인스타그램 구조 변경으로 추출 오류 재발 시 → 터미널에서 아래 실행 후 서버 재시작
echo.
python -m pip install -U yt-dlp
echo.
echo Restarting Instagram Video Downloader on http://127.0.0.1:3001
start "" http://127.0.0.1:3001
python main.py
pause
