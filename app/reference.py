"""Reference analysis: read a YouTube video's structure with yt-dlp.

The studio's own stories are short (a few minutes). Long-form recaps on YouTube
run two hours over a dozen evenly spaced chapters, so the useful thing to copy
from a reference is its shape: how many chapters, how long each one runs, and
how fast the narrator speaks. yt-dlp gives us all of that without downloading
the video itself.
"""
from __future__ import annotations

import json
import logging
import re
import sys
from typing import Any
from urllib.parse import urlparse

log = logging.getLogger(__name__)

MAX_DURATION = 6 * 3600
DEFAULT_WPM = 155


class ReferenceError(RuntimeError):
    pass


def normalize_url(url: str) -> str:
    """Accept a bare video id or a URL; reject anything that is not YouTube."""
    value = (url or "").strip()
    if not value:
        raise ReferenceError("URL referensi kosong.")
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", value):
        return f"https://www.youtube.com/watch?v={value}"
    parsed = urlparse(value if "://" in value else f"https://{value}")
    host = (parsed.hostname or "").lower()
    if host not in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}:
        raise ReferenceError("Hanya tautan YouTube yang didukung.")
    return value


def _timestamp(seconds: float) -> str:
    total = int(round(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _date(raw: str | None) -> str | None:
    if not raw or len(raw) != 8 or not raw.isdigit():
        return None
    return f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"


def summarize(info: dict[str, Any], *, words_per_minute: int | None = None) -> dict[str, Any]:
    """Turn a yt-dlp info dict into the structure a script can be built from."""
    duration = float(info.get("duration") or 0)
    chapters = []
    for item in info.get("chapters") or []:
        start = float(item.get("start_time") or 0)
        chapters.append({
            "index": len(chapters) + 1,
            "title": (item.get("title") or "").strip() or f"Babak {len(chapters) + 1}",
            "start": round(start, 1),
            "start_label": _timestamp(start),
        })

    lengths: list[float] = []
    for i, chapter in enumerate(chapters):
        end = chapters[i + 1]["start"] if i + 1 < len(chapters) else duration
        length = max(0.0, end - chapter["start"])
        chapter["seconds"] = round(length, 1)
        lengths.append(length)

    if not lengths and duration:
        lengths = [duration]

    average = sum(lengths) / len(lengths) if lengths else 0.0
    pace = words_per_minute or DEFAULT_WPM
    blueprint = {
        "chapters": len(chapters) or 1,
        "seconds_per_chapter": round(average, 1),
        "minutes_per_chapter": round(average / 60, 1),
        "words_per_chapter": int(round(average / 60 * pace)),
        "words_per_minute": pace,
        "total_words": int(round(duration / 60 * pace)),
    }

    return {
        "id": info.get("id"),
        "url": info.get("webpage_url") or info.get("original_url"),
        "title": (info.get("title") or "").strip(),
        "channel": info.get("channel") or info.get("uploader"),
        "duration": round(duration, 1),
        "duration_label": _timestamp(duration),
        "view_count": info.get("view_count"),
        "upload_date": _date(info.get("upload_date")),
        "thumbnail": info.get("thumbnail"),
        "chapters": chapters,
        "blueprint": blueprint,
        "captions_used": bool(words_per_minute),
    }


def words_per_minute_from_vtt(text: str) -> int | None:
    """Count spoken words in a WebVTT transcript against its own last cue."""
    cues = re.findall(r"(\d{2}:\d{2}:\d{2}\.\d{3}) --> (\d{2}:\d{2}:\d{2}\.\d{3})", text)
    if not cues:
        return None
    end = _vtt_seconds(cues[-1][1])
    if end <= 0:
        return None
    words = len(re.findall(r"[^\W\d_]+", _vtt_text(text)))
    if words < 20:
        return None
    return int(round(words / (end / 60)))


def _vtt_seconds(stamp: str) -> float:
    hours, minutes, seconds = stamp.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _vtt_text(text: str) -> str:
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped == "WEBVTT" or "-->" in stripped or stripped.isdigit():
            continue
        lines.append(re.sub(r"<[^>]+>", "", stripped))
    return " ".join(lines)


def analyze(url: str, *, with_captions: bool = False, lang: str = "en") -> dict[str, Any]:
    """Fetch metadata (and optionally an auto transcript) for a YouTube video."""
    target = normalize_url(url)
    try:
        import yt_dlp
    except ImportError as exc:  # pragma: no cover - dependency is in requirements
        raise ReferenceError("yt-dlp belum terpasang. Jalankan: pip install yt-dlp") from exc

    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 30,
    }
    if with_captions:
        opts.update({
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": [lang],
            "subtitlesformat": "vtt",
        })

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(target, download=False)
    except Exception as exc:  # yt_dlp.utils.DownloadError and friends
        log.warning("reference fetch failed for %s: %s", target, exc)
        raise ReferenceError(f"Tidak bisa membaca referensi: {str(exc).splitlines()[0][:200]}") from exc

    if info.get("_type") == "playlist":
        entries = [e for e in (info.get("entries") or []) if e]
        if not entries:
            raise ReferenceError("Playlist kosong.")
        info = entries[0]

    duration = float(info.get("duration") or 0)
    if duration > MAX_DURATION:
        raise ReferenceError("Durasi referensi terlalu panjang (maksimal 6 jam).")

    pace = None
    if with_captions:
        pace = words_per_minute_from_vtt(_downloaded_vtt(info, lang) or "")
    return summarize(info, words_per_minute=pace)


def _downloaded_vtt(info: dict[str, Any], lang: str) -> str | None:
    """yt-dlp writes subtitle files next to the download; read the one we asked for."""
    for source in (info.get("requested_subtitles") or {}, info.get("subtitles") or {},
                   info.get("automatic_captions") or {}):
        for key, entry in source.items():
            if not key.startswith(lang):
                continue
            for item in (entry.get("data") or ""), (entry.get("url") or ""):
                if item and item.startswith("WEBVTT"):
                    return item
    return None


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: python -m app.reference <youtube-url> [--captions]", file=sys.stderr)
        return 2
    result = analyze(argv[1], with_captions="--captions" in argv[2:])
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
