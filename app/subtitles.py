"""Subtitle generation (ASS for burn-in, SRT for upload)."""
from __future__ import annotations

import re
from pathlib import Path

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Narration,Noto Sans,{size},&H00FFFFFF,&H000000FF,&H00141210,&H7A000000,-1,0,0,0,100,100,0.6,0,1,{outline},1.4,2,{margin},{margin},{bottom},1
Style: Chapter,Noto Sans,{chapter_size},&H00E6D8C8,&H000000FF,&H00141210,&H96000000,0,0,0,0,100,100,2.0,0,1,2.2,1.0,7,{margin},{margin},{top},1
Style: Title,Noto Sans,{title_size},&H00F2E9DC,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,1.0,0,1,0,0,5,60,60,0,1
Style: Kicker,Noto Sans,{kicker_size},&H00C0B09C,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,8.0,0,1,0,0,5,60,60,0,1
Style: Rule,Noto Sans,20,&H005C8AB4,&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,60,60,0,1
Style: Subtitle2,Noto Sans,{small_size},&H00D9C9B4,&H000000FF,&H00141210,&H96000000,0,0,0,0,100,100,3.0,0,1,2.0,0.8,8,60,60,54,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _ts(seconds: float, sep: str = ".") -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int(seconds % 3600 // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}".replace(".", sep)


def _clean(text: str) -> str:
    text = text.replace("{", "(").replace("}", ")").replace("\\", "/")
    return re.sub(r"\s+", " ", text).strip()


def build_cues(words: list[dict], *, max_chars: int = 64, max_dur: float = 4.8,
               min_dur: float = 1.1) -> list[dict]:
    """Group word timings into readable subtitle cues."""
    cues: list[dict] = []
    buf: list[dict] = []

    def flush() -> None:
        if not buf:
            return
        text = " ".join(w["text"] for w in buf)
        start = buf[0]["start"]
        end = max(buf[-1]["end"], start + min_dur)
        cues.append({"start": start, "end": min(end, start + max_dur + 1.2),
                     "text": _clean(text), "words": list(buf)})
        buf.clear()

    for word in words:
        candidate = " ".join(w["text"] for w in buf + [word])
        too_long = len(candidate) > max_chars
        too_slow = buf and (word["end"] - buf[0]["start"]) > max_dur
        sentence_end = buf and re.search(r"[.!?…]$", buf[-1]["text"])
        if buf and (too_long or too_slow or sentence_end):
            flush()
        buf.append(word)
    flush()

    for i in range(len(cues) - 1):
        cues[i]["end"] = min(cues[i]["end"], cues[i + 1]["start"] - 0.02)
    return [c for c in cues if c["end"] > c["start"] and c["text"]]


HIGHLIGHT = r"{\c&H78BEE6&}"
UNHIGHLIGHT = r"{\c&HFFFFFF&}"


def _karaoke(cue: dict) -> list[tuple[float, float, str]]:
    """One line per word so the spoken word lights up while the cue stays readable."""
    words = cue.get("words") or []
    if len(words) < 2:
        return []
    shots = []
    for i, word in enumerate(words):
        start = max(cue["start"], word["start"])
        end = min(cue["end"], words[i + 1]["start"] if i + 1 < len(words) else cue["end"])
        if end - start < 0.12:
            continue
        parts = [(HIGHLIGHT + _clean(w["text"]) + UNHIGHLIGHT) if j == i else _clean(w["text"])
                 for j, w in enumerate(words)]
        shots.append((start, end, " ".join(parts)))
    return shots


def build_ass(path: Path, *, cues: list[dict], chapters: list[dict], title_card: dict | None,
              width: int, height: int, kicker: str | None = None,
              highlight: bool = False) -> Path:
    scale = min(width, height) / 1080
    portrait = height > width
    header = ASS_HEADER.format(
        w=width, h=height,
        size=int(56 * scale), outline=round(2.8 * scale, 1),
        margin=int(width * 0.06 if portrait else 110 * scale),
        bottom=int(height * 0.15 if portrait else 86 * scale),
        chapter_size=int(30 * scale), top=int(height * 0.06 if portrait else 58 * scale),
        title_size=int(78 * scale), small_size=int(34 * scale),
        kicker_size=int(24 * scale),
    )
    lines = [header]

    if title_card:
        start, end = title_card["start"], title_card["end"]
        if kicker:
            lines.append(
                f"Dialogue: 0,{_ts(start)},{_ts(end)},Kicker,,0,0,0,,"
                f"{{\\fad(700,700)\\pos({width // 2},{int(height * 0.385)})}}"
                f"{_clean(kicker)}"
            )
        lines.append(
            f"Dialogue: 0,{_ts(start)},{_ts(end)},Title,,0,0,0,,"
            f"{{\\fad(700,700)\\pos({width // 2},{int(height * 0.46)})\\blur1}}"
            f"{_clean(title_card['title'])}"
        )
        lines.append(
            f"Dialogue: 0,{_ts(start)},{_ts(end)},Rule,,0,0,0,,"
            f"{{\\fad(700,700)\\pos({width // 2},{int(height * 0.508)})\\p1}}"
            "m -150 0 l 150 0 l 150 2 l -150 2{\\p0}"
        )
        if title_card.get("subtitle"):
            lines.append(
                f"Dialogue: 0,{_ts(start + 0.4)},{_ts(end)},Subtitle2,,0,0,0,,"
                f"{{\\fad(700,700)\\pos({width // 2},{int(height * 0.56)})}}"
                f"{_clean(title_card['subtitle'])}"
            )

    for chapter in chapters:
        lines.append(
            f"Dialogue: 0,{_ts(chapter['start'])},{_ts(chapter['start'] + 5.5)},Chapter,,0,0,0,,"
            f"{{\\fad(500,900)\\fsp1.6}}{_clean(chapter['text'])}"
        )

    for cue in cues:
        shots = _karaoke(cue) if highlight else []
        for k, (start, end, text) in enumerate(shots):
            fade = r"{\fad(140,0)}" if k == 0 else ""
            lines.append(
                f"Dialogue: 0,{_ts(start)},{_ts(end)},Narration,,0,0,0,,{fade}{text}"
            )
        if shots:
            continue
        lines.append(
            f"Dialogue: 0,{_ts(cue['start'])},{_ts(cue['end'])},Narration,,0,0,0,,"
            f"{{\\fad(120,120)}}{cue['text']}"
        )

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _srt_ts(seconds: float) -> str:
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int(seconds % 3600 // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    if ms == 1000:
        s, ms = s + 1, 0
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt(path: Path, cues: list[dict]) -> Path:
    out = []
    for i, cue in enumerate(cues, 1):
        out.append(f"{i}\n{_srt_ts(cue['start'])} --> {_srt_ts(cue['end'])}\n{cue['text']}\n")
    path.write_text("\n".join(out), encoding="utf-8")
    return path
