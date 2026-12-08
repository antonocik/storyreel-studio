"""Narration: edge-tts synthesis with word-level timings for burned-in subtitles."""
from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import edge_tts


def ffprobe_duration(path: str | Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return float(json.loads(out)["format"]["duration"])


def _merge_text(text: str, words: list[dict], duration: float) -> list[dict]:
    """edge-tts strips punctuation from boundary text; put the original tokens back."""
    tokens = text.split()
    if not tokens:
        return words
    if len(tokens) == len(words):
        for token, word in zip(tokens, words):
            word["text"] = token
        return words
    if not words or abs(len(tokens) - len(words)) > max(3, len(tokens) * 0.25):
        return _spread(text, duration)
    # near match: stretch the boundary timings over the real tokens
    starts = [w["start"] for w in words] + [duration]
    merged = []
    for i, token in enumerate(tokens):
        lo = int(i * len(words) / len(tokens))
        hi = max(lo + 1, int((i + 1) * len(words) / len(tokens)))
        merged.append({"start": starts[lo], "end": min(starts[hi], duration), "text": token})
    return merged


def _spread(text: str, duration: float) -> list[dict]:
    """Fallback timing when the service sends no word boundaries: even spread by length."""
    tokens = text.split()
    if not tokens:
        return []
    weights = [max(1, len(t)) for t in tokens]
    total = sum(weights)
    words, cursor = [], 0.0
    for token, weight in zip(tokens, weights):
        span = duration * weight / total
        words.append({"start": cursor, "end": cursor + span, "text": token})
        cursor += span
    return words


async def synthesize(text: str, voice: str, out_path: Path, *,
                     rate: str = "+0%", volume: str = "+0%", pitch: str = "+0Hz",
                     retries: int = 4) -> dict:
    """Render `text` to an mp3 and return its word timings (seconds)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            communicate = edge_tts.Communicate(
                text, voice, rate=rate, volume=volume, pitch=pitch, boundary="WordBoundary",
            )
            audio = bytearray()
            words: list[dict] = []

            async def consume() -> None:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        audio.extend(chunk["data"])
                    elif chunk["type"] in {"WordBoundary", "SentenceBoundary"}:
                        words.append({
                            "start": chunk["offset"] / 10_000_000,
                            "end": (chunk["offset"] + chunk["duration"]) / 10_000_000,
                            "text": chunk["text"],
                        })

            await asyncio.wait_for(consume(), timeout=90)
            if not audio:
                raise RuntimeError("edge-tts returned no audio")
            out_path.write_bytes(bytes(audio))
            duration = ffprobe_duration(out_path)
            return {"path": str(out_path), "duration": duration,
                    "words": _merge_text(text, words, duration) if words else _spread(text, duration)}
        except Exception as exc:  # noqa: BLE001 - retried, then raised to the job
            last_error = exc
            await asyncio.sleep(2 + attempt * 3)
    raise RuntimeError(f"TTS failed for voice {voice}: {last_error}")
