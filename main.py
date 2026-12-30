from __future__ import annotations

import os
from pathlib import Path
from typing import AsyncIterator

import httpx
import uvicorn
import yt_dlp
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from extractor import (
    BASE_DIR,
    DEFAULT_COOKIES_PATH,
    ExtractResult,
    extract_instagram_media,
    is_allowed_cdn_url,
    strip_ansi,
)

INDEX_FILE: Path = BASE_DIR / "index.html"
DEFAULT_PORT: int = int(os.getenv("PORT", "3001"))

app = FastAPI(
    title="Local Instagram Video Downloader API",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


class ExtractRequest(BaseModel):
    """Request body for extracting media metadata from an Instagram URL."""

    url: str
    cookies_from_browser: str | None = "auto"


@app.get("/", include_in_schema=False)
def serve_frontend() -> FileResponse:
    """Serve the single-file HTML frontend from the workspace directory."""
    if not INDEX_FILE.is_file():
        raise HTTPException(status_code=404, detail="index.html not found.")
    return FileResponse(INDEX_FILE, media_type="text/html; charset=utf-8")


@app.get("/api/health")
def health_check() -> dict[str, object]:
    """Return backend runtime status, yt-dlp version, and cookies file detection."""
    return {
        "status": "ok",
        "yt_dlp_version": yt_dlp.version.__version__,
        "cookies_file_detected": DEFAULT_COOKIES_PATH.is_file(),
        "port": DEFAULT_PORT,
    }


@app.post("/api/cookies")
async def upload_cookies_file(file: UploadFile = File(...)) -> dict[str, object]:
    """Validate and save an uploaded Netscape-format cookies.txt file locally."""
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded cookies file is empty.")
    if len(raw_bytes) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Cookies file is too large (max 5 MB).")

    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="Cookies file must be UTF-8 text.") from exc

    lines = [line for line in text.splitlines() if line.strip()]
    has_netscape_header = any("Netscape HTTP Cookie File" in line for line in lines[:5])
    has_tab_cookie = any(not line.startswith("#") and line.count("\t") >= 6 for line in lines)
    if not (has_netscape_header or has_tab_cookie):
        raise HTTPException(
            status_code=400,
            detail="Invalid format. Export cookies in Netscape cookies.txt format.",
        )

    DEFAULT_COOKIES_PATH.write_text(text, encoding="utf-8")
    return {
        "status": "ok",
        "cookies_file_detected": True,
        "has_instagram_cookies": "instagram.com" in text.lower(),
    }


@app.delete("/api/cookies")
def delete_cookies_file() -> dict[str, object]:
    """Remove the local cookies.txt file if present."""
    if DEFAULT_COOKIES_PATH.is_file():
        DEFAULT_COOKIES_PATH.unlink()
    return {
        "status": "ok",
        "cookies_file_detected": False,
    }


@app.post("/api/extract", response_model=ExtractResult)
def extract_media(payload: ExtractRequest) -> ExtractResult:
    """Extract direct CDN media URLs and metadata for a given Instagram URL."""
    try:
        return extract_instagram_media(
            payload.url,
            cookies_from_browser=payload.cookies_from_browser,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except yt_dlp.utils.DownloadError as exc:
        clean_error = strip_ansi(str(exc))
        if "cookies" in clean_error.lower() or "login required" in clean_error.lower():
            clean_error += (
                " | Tip: Select a logged-in browser in 'Cookies Source' (close it if locked on Windows) "
                "or place cookies.txt next to main.py."
            )
        raise HTTPException(status_code=422, detail=f"Extraction failed: {clean_error}") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Unexpected error: {strip_ansi(str(exc))}") from exc


@app.get("/api/download")
async def proxy_download(
    url: str = Query(..., description="Direct Instagram CDN media URL"),
    filename: str = Query("instagram_video.mp4", description="Target download filename"),
) -> StreamingResponse:
    """Stream an Instagram CDN media file through the local server with attachment headers."""
    if not is_allowed_cdn_url(url):
        raise HTTPException(status_code=400, detail="Download URL host is not allowed.")

    safe_filename = Path(filename).name.replace('"', "").replace("\r", "").replace("\n", "")
    if not safe_filename:
        safe_filename = "instagram_video.mp4"

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        "Referer": "https://www.instagram.com/",
    }

    client = httpx.AsyncClient(follow_redirects=True, timeout=60.0)
    try:
        request = client.build_request("GET", url, headers=headers)
        response = await client.send(request, stream=True)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        await client.aclose()
        raise HTTPException(status_code=502, detail=f"Failed to fetch media stream: {exc}") from exc

    media_type = response.headers.get("content-type", "application/octet-stream")
    content_length = response.headers.get("content-length")

    async def body_iterator() -> AsyncIterator[bytes]:
        try:
            async for chunk in response.aiter_bytes(chunk_size=1024 * 128):
                yield chunk
        finally:
            await response.aclose()
            await client.aclose()

    download_headers = {
        "Content-Disposition": f'attachment; filename="{safe_filename}"',
    }
    if content_length:
        download_headers["Content-Length"] = content_length

    return StreamingResponse(body_iterator(), media_type=media_type, headers=download_headers)


if __name__ == "__main__":
    uvicorn.run("main:app", host="127.0.0.1", port=DEFAULT_PORT, reload=True)
