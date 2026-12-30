from __future__ import annotations

from pathlib import Path
import re
from typing import Any
from urllib.parse import urlparse

import yt_dlp
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_COOKIES_PATH = BASE_DIR / "cookies.txt"
ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")

ALLOWED_BROWSERS = {"chrome", "edge", "firefox", "brave", "opera", "vivaldi", "chromium"}

ALLOWED_INSTAGRAM_HOSTS = {
    "instagram.com",
    "www.instagram.com",
    "m.instagram.com",
    "instagr.am",
}

ALLOWED_CDN_SUFFIXES = (
    ".cdninstagram.com",
    ".fbcdn.net",
    ".instagram.com",
    ".fbsbx.com",
)


class MediaItem(BaseModel):
    """Normalized metadata for a single extracted Instagram media entry."""

    index: int
    media_type: str = Field(description="video or image")
    title: str
    url: str
    thumbnail: str | None = None
    ext: str = "mp4"
    width: int | None = None
    height: int | None = None
    duration: float | None = None
    filesize_approx: int | None = None
    filename: str


class ExtractResult(BaseModel):
    """Normalized API response payload returned by the extractor module."""

    source_url: str
    id: str | None = None
    title: str
    uploader: str | None = None
    uploader_id: str | None = None
    thumbnail: str | None = None
    item_count: int
    items: list[MediaItem]
    cookies_used: bool = False


def validate_instagram_url(raw_url: str) -> str:
    """Validate that the submitted URL belongs to a supported Instagram host."""
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("Please provide an Instagram URL.")

    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("URL must start with http:// or https://.")

    hostname = (parsed.hostname or "").lower()
    if hostname not in ALLOWED_INSTAGRAM_HOSTS:
        raise ValueError("Only instagram.com URLs are supported.")

    return cleaned


def is_allowed_cdn_url(raw_url: str) -> bool:
    """Guard the proxy download endpoint against arbitrary host SSRF requests."""
    parsed = urlparse(raw_url.strip())
    if parsed.scheme not in {"http", "https"}:
        return False
    hostname = (parsed.hostname or "").lower()
    return any(hostname == suffix.lstrip(".") or hostname.endswith(suffix) for suffix in ALLOWED_CDN_SUFFIXES)


def _select_best_media_url(entry: dict[str, Any]) -> tuple[str | None, str, int | None, int | None, int | None]:
    """Select the highest-quality progressive MP4 URL or fallback direct URL."""
    direct_url = entry.get("url")
    ext = str(entry.get("ext") or "mp4").lower()
    width = entry.get("width")
    height = entry.get("height")
    filesize = entry.get("filesize") or entry.get("filesize_approx")

    formats: list[dict[str, Any]] = entry.get("formats") or []
    mp4_progressive = [
        fmt
        for fmt in formats
        if fmt.get("url")
        and fmt.get("ext") == "mp4"
        and fmt.get("vcodec") not in (None, "none")
        and fmt.get("acodec") not in (None, "none")
    ]
    if mp4_progressive:
        best = max(
            mp4_progressive,
            key=lambda fmt: (
                fmt.get("height") or 0,
                fmt.get("tbr") or 0,
                fmt.get("filesize") or fmt.get("filesize_approx") or 0,
            ),
        )
        return (
            best["url"],
            "mp4",
            best.get("width") or width,
            best.get("height") or height,
            best.get("filesize") or best.get("filesize_approx") or filesize,
        )

    if direct_url:
        return direct_url, ext, width, height, filesize

    if formats:
        fallback_candidates = [fmt for fmt in formats if fmt.get("url")]
        if fallback_candidates:
            best = max(
                fallback_candidates,
                key=lambda fmt: (fmt.get("height") or 0, fmt.get("tbr") or 0),
            )
            return (
                best["url"],
                str(best.get("ext") or "mp4").lower(),
                best.get("width") or width,
                best.get("height") or height,
                best.get("filesize") or best.get("filesize_approx") or filesize,
            )

    return None, ext, width, height, filesize


def _sanitize_filename(base: str, ext: str, index: int) -> str:
    """Create a filesystem-safe download filename."""
    allowed = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in base)
    compact = "_".join(part for part in allowed.split("_") if part)[:48] or "instagram_media"
    suffix = f"_{index}" if index > 1 else ""
    safe_ext = "".join(ch for ch in ext.lower() if ch.isalnum()) or "mp4"
    return f"{compact}{suffix}.{safe_ext}"


def _build_media_item(entry: dict[str, Any], index: int, fallback_id: str) -> MediaItem | None:
    """Convert a raw yt-dlp entry dict into a normalized MediaItem."""
    media_url, ext, width, height, filesize = _select_best_media_url(entry)
    if not media_url:
        return None

    media_type = "image" if ext in {"jpg", "jpeg", "png", "webp"} else "video"
    title = str(entry.get("title") or f"Instagram Media {index}").strip()
    entry_id = str(entry.get("id") or fallback_id or f"media_{index}")
    filename = _sanitize_filename(entry_id, ext, index)

    return MediaItem(
        index=index,
        media_type=media_type,
        title=title,
        url=media_url,
        thumbnail=entry.get("thumbnail"),
        ext=ext,
        width=width,
        height=height,
        duration=entry.get("duration"),
        filesize_approx=int(filesize) if isinstance(filesize, (int, float)) else None,
        filename=filename,
    )


def strip_ansi(text: str) -> str:
    """Remove ANSI escape codes produced by yt-dlp error strings."""
    return ANSI_ESCAPE_RE.sub("", text).strip()


def extract_instagram_media(
    raw_url: str,
    cookies_path: Path | None = None,
    cookies_from_browser: str | None = None,
) -> ExtractResult:
    """Extract downloadable Instagram media metadata using yt-dlp without saving files locally."""
    url = validate_instagram_url(raw_url)
    resolved_cookies = cookies_path or DEFAULT_COOKIES_PATH
    browser_name = (cookies_from_browser or "").strip().lower()
    cookies_used = False

    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "no_color": True,
        "skip_download": True,
        "format": "best[ext=mp4]/best",
        "noplaylist": False,
        "socket_timeout": 20,
    }

    if browser_name and browser_name != "none" and browser_name != "auto":
        if browser_name not in ALLOWED_BROWSERS:
            raise ValueError(f"Unsupported browser for cookies: {browser_name}")
        ydl_opts["cookiesfrombrowser"] = (browser_name,)
        cookies_used = True
    elif browser_name != "none" and resolved_cookies.is_file():
        ydl_opts["cookiefile"] = str(resolved_cookies)
        cookies_used = True

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)

    if not info:
        raise ValueError("No media metadata could be extracted from the provided URL.")

    raw_entries = info.get("entries")
    entries = [entry for entry in raw_entries if isinstance(entry, dict)] if raw_entries else [info]

    fallback_id = str(info.get("id") or "instagram_post")
    items: list[MediaItem] = []
    for idx, entry in enumerate(entries, start=1):
        item = _build_media_item(entry, idx, fallback_id)
        if item is not None:
            items.append(item)

    if not items:
        raise ValueError("No downloadable media stream was found for this post.")

    return ExtractResult(
        source_url=url,
        id=info.get("id"),
        title=str(info.get("title") or "Instagram Post").strip(),
        uploader=info.get("uploader"),
        uploader_id=info.get("uploader_id"),
        thumbnail=info.get("thumbnail") or items[0].thumbnail,
        item_count=len(items),
        items=items,
        cookies_used=cookies_used,
    )
