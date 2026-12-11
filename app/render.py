"""ffmpeg rendering: Ken Burns scenes, concat, subtitle burn-in and audio mix."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

FPS = 30
ROOT = Path(__file__).resolve().parent.parent


def ensure_tools() -> None:
    """Put a bundled ffmpeg on PATH when the system one is missing.

    The container image has no ffmpeg package, so a static build kept in
    `tools/ffmpeg` (or pointed at by FFMPEG_DIR) is the only way a render works
    when the server was not started through run.sh.
    """
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return
    from .config import settings

    candidates = [settings.ffmpeg_dir, os.getenv("FFMPEG_DIR", ""),
                  str(ROOT / "tools" / "ffmpeg")]
    for candidate in candidates:
        if candidate and (Path(candidate) / "ffmpeg").exists():
            os.environ["PATH"] = f"{candidate}{os.pathsep}{os.environ.get('PATH', '')}"
            return
    try:  # last resort: the pip wheel that ships static binaries
        import static_ffmpeg  # type: ignore
    except Exception:  # noqa: BLE001 - optional dependency
        return
    static_ffmpeg.add_paths()


ensure_tools()


def run(cmd: list[str], cwd: Path | None = None) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(cwd) if cwd else None)
    if proc.returncode != 0:
        tail = (proc.stderr or "")[-2500:]
        raise RuntimeError(f"ffmpeg error ({Path(cmd[0]).name}): {tail}")


def probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    data = json.loads(out)
    video = next((s for s in data["streams"] if s["codec_type"] == "video"), {})
    return {
        "duration": float(data["format"].get("duration", 0.0)),
        "width": int(video.get("width", 0)),
        "height": int(video.get("height", 0)),
        "size": int(data["format"].get("size", 0)),
    }


def _motion(index: int, frames: int, width: int, height: int) -> str:
    """Alternate slow push-ins, pull-outs and pans so the edit never feels static."""
    mode = index % 4
    t = f"on/{max(frames - 1, 1)}"
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if mode == 0:
        z, x, y = f"1+0.11*{t}", cx, cy
    elif mode == 1:
        z, x, y = f"1.11-0.11*{t}", cx, cy
    elif mode == 2:
        z, x, y = "1.09", f"(iw-iw/zoom)*{t}", cy
    else:
        z, x, y = "1.09", cx, f"(ih-ih/zoom)*(1-{t})"
    return (f"scale={width * 2}:-2:flags=lanczos,"
            f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={width}x{height}:fps={FPS},"
            f"format=yuv420p")


def render_still(image: Path, out: Path, duration: float, *, width: int, height: int,
                 index: int = 0) -> Path:
    frames = max(2, int(round(duration * FPS)))
    run([
        "ffmpeg", "-y", "-v", "error", "-i", str(image),
        "-vf", _motion(index, frames, width, height),
        "-r", str(FPS), "-frames:v", str(frames),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", str(out),
    ])
    return out


def concat_videos(parts: list[Path], out: Path) -> Path:
    listing = out.with_suffix(".txt")
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", str(listing), "-c", "copy", str(out)])
    listing.unlink(missing_ok=True)
    return out


def finalize(video: Path, narration: Path, music: Path, ass: Path, out: Path, *,
             duration: float, burn: bool = True, music_gain: float = 0.55,
             workdir: Path | None = None) -> Path:
    """Burn subtitles and mix narration with a ducked music bed in one pass."""
    fade_out = max(0.0, duration - 6)
    video_chain = "[0:v]ass=subtitles.ass[v];" if burn else "[0:v]null[v];"
    filtergraph = (
        video_chain +
        "[1:a]aresample=48000,asplit=2[narr][key];"
        f"[2:a]volume={music_gain:.2f},aresample=48000,"
        f"afade=t=in:st=0:d=4,afade=t=out:st={fade_out:.2f}:d=6[music];"
        "[music][key]sidechaincompress=threshold=0.03:ratio=6:attack=15:release=350[duck];"
        "[narr][duck]amix=inputs=2:duration=first:dropout_transition=0,"
        "loudnorm=I=-16:TP=-1.5:LRA=11[a]"
    )
    run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(video), "-i", str(narration), "-i", str(music),
        "-filter_complex", filtergraph,
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart", "-shortest", str(out),
    ], cwd=workdir)
    return out
