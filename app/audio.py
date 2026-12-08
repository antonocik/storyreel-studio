"""Audio helpers: procedural ambient score, narration assembly and mixing."""
from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np

SR = 44100

# chord voicings (semitone offsets from root) for a calm, cinematic bed
PROGRESSIONS = {
    "warm": [[0, 3, 7, 12], [-4, 3, 8, 12], [-7, 0, 5, 12], [-2, 3, 7, 14]],
    "tense": [[0, 3, 7, 10], [0, 4, 7, 11], [-3, 2, 7, 10], [-5, 0, 7, 12]],
    "hopeful": [[0, 4, 7, 12], [2, 7, 11, 14], [-3, 4, 9, 12], [-5, 2, 7, 12]],
}


def _note(freq: float, duration: int, amp: float, detune: float = 0.0) -> np.ndarray:
    t = np.arange(duration) / SR
    env = np.minimum(1.0, t / 1.8) * np.minimum(1.0, (duration / SR - t) / 2.2)
    env = np.clip(env, 0, 1) ** 1.4
    sig = np.sin(2 * np.pi * (freq + detune) * t)
    sig += 0.35 * np.sin(2 * np.pi * (freq * 2 + detune) * t)
    sig += 0.14 * np.sin(2 * np.pi * (freq * 3) * t)
    return (sig * env * amp).astype(np.float32)


def make_music(duration: float, out_path: Path, *, mood: str = "warm", root: int = 220) -> Path:
    """Write a looping ambient pad of `duration` seconds (stereo wav)."""
    progression = PROGRESSIONS.get(mood, PROGRESSIONS["warm"])
    total = int(duration * SR) + SR
    left = np.zeros(total, dtype=np.float32)
    right = np.zeros(total, dtype=np.float32)

    bar = int(7.5 * SR)
    pos, idx = 0, 0
    while pos < total:
        chord = progression[idx % len(progression)]
        for k, semi in enumerate(chord):
            freq = root * (2 ** (semi / 12)) * (0.5 if k == 0 else 1.0)
            voice = _note(freq, min(bar + SR, total - pos), amp=0.10 / (1 + k * 0.45))
            end = pos + len(voice)
            left[pos:end] += voice * 0.95
            right[pos:end] += np.roll(voice, int(0.011 * SR)) * 0.95
        pos += bar
        idx += 1

    # airy noise bed + slow swell
    noise = np.random.default_rng(7).normal(0, 0.012, total).astype(np.float32)
    kernel = np.ones(2048, dtype=np.float32) / 2048
    noise = np.convolve(noise, kernel, mode="same")
    left += noise
    right += np.roll(noise, 900)

    swell = 0.72 + 0.28 * np.sin(np.linspace(0, 2 * np.pi * max(1, duration / 26), total))
    left *= swell
    right *= swell

    peak = max(np.abs(left).max(), np.abs(right).max(), 1e-6)
    gain = 0.42 / peak
    stereo = np.stack([left * gain, right * gain], axis=1)
    pcm = np.clip(stereo, -1, 1)
    pcm = (pcm * 32767).astype(np.int16)

    with wave.open(str(out_path), "wb") as fh:
        fh.setnchannels(2)
        fh.setsampwidth(2)
        fh.setframerate(SR)
        fh.writeframes(pcm.tobytes())
    return out_path


def _run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {' '.join(cmd[:8])}…\n{proc.stderr[-1500:]}")


def to_wav(src: Path, dst: Path) -> Path:
    _run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-ar", str(SR), "-ac", "2",
          "-c:a", "pcm_s16le", str(dst)])
    return dst


def silence(seconds: float, dst: Path) -> Path:
    _run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
          f"anullsrc=r={SR}:cl=stereo", "-t", f"{max(seconds, 0.01):.3f}",
          "-c:a", "pcm_s16le", str(dst)])
    return dst


def concat_wavs(files: list[Path], dst: Path) -> Path:
    listing = dst.with_suffix(".txt")
    listing.write_text("".join(f"file '{f.as_posix()}'\n" for f in files), encoding="utf-8")
    _run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
          "-i", str(listing), "-c:a", "pcm_s16le", "-ar", str(SR), "-ac", "2", str(dst)])
    listing.unlink(missing_ok=True)
    return dst
