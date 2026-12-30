# LocalReel — Local Instagram Video Downloader

로컬 PC에서 바로 실행할 수 있는 **단일 HTML 프론트엔드 + FastAPI / yt-dlp 백엔드** 세트입니다.

## 파일 구성
- `extractor.py`: 인스타그램 URL 검증, `yt-dlp` 기반 단일/캐러셀 미디어 추출, CDN 허용 목록(SSRF 방지) 로직
- `main.py`: FastAPI 백엔드 서버 (포트 `3001`, 프론트엔드 정적 서빙 + 추출/쿠키 업로드/다운로드 프록시 API)
- `index.html`: 별도 빌드 도구가 필요 없는 단일 HTML/CSS/JS UI (`LocalReel`)
- `requirements.txt`: 파이썬 패키지 목록
- `start.bat`: Windows 원클릭 실행 스크립트
- `error_Start.bat`: `yt-dlp` 최신 버전 업데이트 후 서버 재시작 스크립트

## 다른 컴퓨터에서 실행 방법
1. Python 3.11+ 설치 확인 후 패키지 설치:
   ```powershell
   pip install -r requirements.txt
   ```
2. 서버 실행:
   - `start.bat` 더블클릭, 또는 터미널에서:
     ```powershell
     python main.py
     ```
3. 브라우저 접속:
   - `http://127.0.0.1:3001`
   - *(또는 `index.html` 파일을 직접 열어도 자동으로 `http://127.0.0.1:3001` API에 연결됩니다.)*

## 쿠키 연동 (로그인 요구 / 차단 시)
인스타그램이 추출을 차단하거나 로그인을 요구하는 경우:
1. 브라우저 확장 프로그램(*Get cookies.txt LOCALLY*)으로 로그인된 `instagram.com` 탭의 쿠키를 **Netscape 형식**으로 내보냅니다.
2. 웹 UI의 **Upload cookies.txt** 버튼으로 업로드합니다. (`main.py`와 같은 폴더에 `cookies.txt`로 저장됩니다.)
3. 기본값(`Auto (cookies.txt)`) 상태로 두면 재실행 시에도 자동으로 인식됩니다.

> ⚠️ `cookies.txt`, `*cookies*.txt`, 다운로드된 `*.mp4` 파일은 `.gitignore`에 제외되어 있으므로 GitHub에 절대 업로드하지 마세요.

## 문제 해결 (인스타그램 구조 변경 시)
추출 오류가 재발하면 기존 서버 창을 닫고 `error_Start.bat`을 실행하거나, 터미널에서 아래 명령 실행 후 서버를 재시작하세요.
```powershell
python -m pip install -U yt-dlp
```
