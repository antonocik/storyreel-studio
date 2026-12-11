"""Scene artwork: AI image generation with a deterministic procedural fallback."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import logging
import math
import random
import threading
import re
import time
from pathlib import Path

import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageEnhance

from .config import settings

log = logging.getLogger(__name__)


class _RateGate:
    """Spaces image requests out; Gemini's free tier is per-minute rate limited.

    A thread lock (not asyncio.Lock) keeps this safe across the short-lived event
    loops each render job creates, and across worker threads.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            start = max(now, self._next)
            self._next = start + settings.image_min_interval
        if start > now:
            time.sleep(start - now)


_gate = _RateGate()


def _seed(prompt: str, index: int) -> int:
    return int(hashlib.sha1(f"{prompt}:{index}".encode()).hexdigest()[:8], 16)


GEMINI_ASPECTS = ("21:9", "16:9", "3:2", "4:3", "5:4", "1:1", "4:5", "3:4", "2:3", "9:16")


def _aspect_ratio(width: int, height: int) -> str:
    target = width / height
    return min(GEMINI_ASPECTS, key=lambda a: abs(
        int(a.split(":")[0]) / int(a.split(":")[1]) - target))


def _retry_delay(body: str, attempt: int) -> float:
    match = re.search(r'"retryDelay"\s*:\s*"(\d+(?:\.\d+)?)s"', body)
    if match:
        return min(float(match.group(1)) + 1, 90)
    return min(6 + attempt * 8, 60)


async def _gemini_image(prompt: str, width: int, height: int) -> bytes:
    url = (f"{settings.gemini_base_url.rstrip('/')}"
           f"/models/{settings.gemini_image_model}:generateContent")
    image_config = {"aspectRatio": _aspect_ratio(width, height)}
    if settings.gemini_image_size:
        image_config["imageSize"] = settings.gemini_image_size
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt[:4000]}]}],
        "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": image_config},
    }
    headers = {"x-goog-api-key": settings.gemini_api_key, "Content-Type": "application/json"}
    last = "unknown error"
    for attempt in range(4):
        _gate.wait()
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(180, connect=15)) as client:
                resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                for candidate in data.get("candidates", []):
                    for part in candidate.get("content", {}).get("parts", []):
                        blob = part.get("inlineData") or part.get("inline_data") or {}
                        if blob.get("data"):
                            return base64.b64decode(blob["data"])
                reason = (data.get("promptFeedback") or {}).get("blockReason") \
                    or (data.get("candidates") or [{}])[0].get("finishReason") or "empty response"
                raise RuntimeError(f"Gemini returned no image ({reason})")
            last = f"HTTP {resp.status_code}: {resp.text[:200]}"
            if resp.status_code not in (429, 500, 502, 503, 504):
                raise RuntimeError(f"Gemini image rejected the request ({last})")
            await asyncio.sleep(_retry_delay(resp.text, attempt))
        except RuntimeError:
            raise
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
            await asyncio.sleep(4 + attempt * 4)
    raise RuntimeError(f"Gemini image failed ({last})")


async def _freellm_image(prompt: str, width: int, height: int) -> bytes:
    """Draw one scene through the FreeLLMAPI router's image endpoint."""
    url = settings.freellm_base_url.rstrip("/") + "/images/generations"
    headers = {"Content-Type": "application/json"}
    if settings.freellm_api_key:
        headers["Authorization"] = f"Bearer {settings.freellm_api_key}"
    payload = {
        "model": settings.freellm_image_model or "auto",
        "prompt": prompt[:2000],
        "n": 1,
        "size": f"{width}x{height}",
        "response_format": "b64_json",
    }
    last = "unknown error"
    for attempt in range(2):
        _gate.wait()
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(180, connect=10)) as client:
                resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code == 200:
                item = ((resp.json().get("data") or [{}])[0]) or {}
                if item.get("b64_json"):
                    return base64.b64decode(item["b64_json"])
                if item.get("url"):
                    async with httpx.AsyncClient(timeout=httpx.Timeout(120, connect=10),
                                                 follow_redirects=True) as client:
                        img = await client.get(item["url"])
                    if img.status_code == 200 and img.content:
                        return img.content
                    last = f"unduh gambar gagal (HTTP {img.status_code})"
                else:
                    last = "router tidak mengembalikan gambar"
                await asyncio.sleep(3 + attempt * 4)
                continue
            last = f"HTTP {resp.status_code}: {resp.text[:200]}"
            if resp.status_code in {400, 401, 403, 404}:
                raise RuntimeError(f"FreeLLMAPI menolak permintaan gambar ({last})")
            await asyncio.sleep(3 + attempt * 4)
        except RuntimeError:
            raise
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
            await asyncio.sleep(3 + attempt * 4)
    raise RuntimeError(f"FreeLLMAPI image failed ({last})")


def _gradient(size: tuple[int, int], top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    w, h = size
    base = Image.new("RGB", (1, h))
    px = base.load()
    for y in range(h):
        t = y / max(h - 1, 1)
        px[0, y] = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
    return base.resize((w, h), Image.BICUBIC)


def _shift(color: tuple[int, int, int], factor: float, warm_bias: float = 0.0) -> tuple[int, int, int]:
    r, g, b = color
    return (max(0, min(255, int(r * factor + warm_bias * 26))),
            max(0, min(255, int(g * factor + warm_bias * 8))),
            max(0, min(255, int(b * factor - warm_bias * 18))))


def _mangrove(draw: ImageDraw.ImageDraw, x: int, base: int, height: int,
              color: tuple[int, int, int, int], rng: random.Random) -> None:
    width = max(2, height // 14)
    draw.polygon([(x - width, base), (x + width, base), (x + width // 2, base - height),
                  (x - width // 2, base - height)], fill=color)
    for _ in range(rng.randint(3, 6)):
        cx = x + rng.randint(-height // 4, height // 4)
        cy = base - height + rng.randint(-height // 8, height // 5)
        r = max(4, height // rng.randint(5, 8))
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color)


def _stilt_house(draw: ImageDraw.ImageDraw, x: int, base: int, scale: int,
                 color: tuple[int, int, int, int], lamp: tuple[int, int, int]) -> None:
    body_h, body_w = int(scale * 0.55), scale
    roof_h = int(scale * 0.34)
    draw.rectangle([x, base - body_h, x + body_w, base], fill=color)
    draw.polygon([(x - int(scale * 0.16), base - body_h),
                  (x + body_w + int(scale * 0.16), base - body_h),
                  (x + body_w // 2, base - body_h - roof_h)], fill=color)
    for leg in (0.18, 0.82):
        lx = x + int(body_w * leg)
        draw.line([lx, base, lx, base + int(scale * 0.22)], fill=color, width=max(2, scale // 26))
    win = max(3, scale // 8)
    draw.rectangle([x + body_w // 2 - win // 2, base - body_h // 2 - win // 2,
                    x + body_w // 2 + win // 2, base - body_h // 2 + win // 2], fill=(*lamp, 210))


def _boat(draw: ImageDraw.ImageDraw, x: int, y: int, width: int,
          color: tuple[int, int, int, int]) -> None:
    hull = width // 5
    draw.polygon([(x, y), (x + width, y), (x + int(width * 0.82), y + hull),
                  (x + int(width * 0.18), y + hull)], fill=color)
    draw.line([x + width // 2, y, x + width // 2, y - int(width * 0.55)],
              fill=color, width=max(2, width // 40))


def _birds(draw: ImageDraw.ImageDraw, cx: int, cy: int, spread: int, count: int,
           color: tuple[int, int, int, int], rng: random.Random) -> None:
    for _ in range(count):
        bx = cx + rng.randint(-spread, spread)
        by = cy + rng.randint(-spread // 3, spread // 3)
        size = rng.randint(max(4, spread // 12), max(6, spread // 7))
        draw.arc([bx - size, by - size // 2, bx, by + size // 2], 200, 340,
                 fill=color, width=2)
        draw.arc([bx, by - size // 2, bx + size, by + size // 2], 200, 340,
                 fill=color, width=2)


def procedural_art(prompt: str, size: tuple[int, int], palette: list[tuple[int, int, int]] | None = None,
                   index: int = 0) -> Image.Image:
    """Paint an abstract cinematic backdrop that always succeeds offline."""
    w, h = size
    rng = random.Random(_seed(prompt, index))
    palette = palette or [(18, 24, 34), (54, 66, 84), (186, 150, 96)]
    dark, mid, warm = palette
    mood = rng.choice(["dawn", "day", "dusk", "night"])
    night = mood == "night"
    light = {"dawn": 1.05, "day": 1.25, "dusk": 0.95, "night": 0.55}[mood]
    sky_lo = _shift(mid, light * rng.uniform(0.85, 1.05), 0.4 if mood == "dawn" else 0.0)
    sky_hi = _shift(dark, 1.15 if not night else 0.8)
    if mood == "dusk":
        sky_lo = _shift(sky_lo, 0.9, 1.2)

    img = _gradient(size, sky_lo, sky_hi)
    tint = {"dawn": ((255, 186, 158), 0.10), "day": ((186, 210, 236), 0.07),
            "dusk": ((255, 152, 92), 0.12), "night": ((58, 78, 122), 0.14)}[mood]
    img = Image.blend(img, Image.new("RGB", size, tint[0]), tint[1])
    draw = ImageDraw.Draw(img, "RGBA")

    if night:
        for _ in range(int(w * h / 5200)):
            sx, sy = rng.randrange(w), rng.randrange(int(h * 0.6))
            r = rng.choice([1, 1, 1, 2])
            draw.ellipse([sx, sy, sx + r, sy + r], fill=(255, 250, 235, rng.randint(90, 210)))

    # sun / moon glow
    cx, cy = int(w * rng.uniform(0.18, 0.82)), int(h * rng.uniform(0.16, 0.44))
    radius = int(h * rng.uniform(0.07, 0.17) * (0.7 if night else 1.0))
    for r in range(radius, 0, -max(1, radius // 26)):
        alpha = int((50 if night else 68) * (1 - r / radius) ** 2)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*warm, alpha))
    core = _shift(warm, 1.15, 0.6) if not night else (238, 240, 232)
    draw.ellipse([cx - radius // 3, cy - radius // 3, cx + radius // 3, cy + radius // 3],
                 fill=(*[min(255, c + 70) for c in core], 220))

    # layered ridges: rolling hills or jagged peaks
    horizon = int(h * rng.uniform(0.5, 0.7))
    jagged = rng.random() < 0.45
    layers = rng.randint(3, 5)
    for layer in range(layers):
        shade = _shift(mid, 0.5 - layer * 0.09)
        points = [(0, h)]
        step = max(14, w // rng.randint(10, 22))
        base_y = horizon + int(layer * h * 0.04)
        amp = h * rng.uniform(0.05, 0.16) * (1 - layer / (layers + 1))
        phase = rng.uniform(0, 6.28)
        for x in range(0, w + step, step):
            wave = math.sin(x / w * (3 if jagged else 1.6) * 6.28 + phase)
            y = base_y - int(abs(wave) * amp if jagged else (wave + 1) * amp * 0.5)
            points.append((x, y + rng.randint(-2, 2)))
        points.append((w, h))
        draw.polygon(points, fill=(*shade, 240))

    # water reflection band
    water_top = horizon + int(h * rng.uniform(0.08, 0.14))
    draw.rectangle([0, water_top, w, h], fill=(*_shift(dark, 0.55), 210))
    for _ in range(80):
        y = water_top + int((h - water_top) * rng.random() ** 1.6)
        length = int(w * rng.uniform(0.03, 0.24))
        x = int(rng.uniform(0, w - length))
        alpha = int(95 * (1 - (y - water_top) / max(h - water_top, 1)))
        draw.line([x, y, x + length, y], fill=(*warm, max(0, alpha)), width=1)

    # foreground landmarks, picked per scene so chapters look different
    bank = int(h * rng.uniform(0.9, 0.96))
    edge = [(0, h)]
    step = max(24, w // 24)
    for x in range(0, w + step, step):
        edge.append((x, bank + int(math.sin(x / w * 6.28 * rng.uniform(1.2, 2.4)) * h * 0.012)))
    edge.append((w, h))
    draw.polygon(edge, fill=(*_shift(dark, 0.38), 250))
    # props sit on the near bank, so they need a tone that separates from it
    prop = (*_shift(mid, 0.55), 250)
    props = rng.sample(["trees", "house", "boat", "birds", "reeds"], k=rng.randint(1, 2))
    if "trees" in props:
        for _ in range(rng.randint(2, 4)):
            tx = int(w * rng.uniform(0.02, 0.9))
            _mangrove(draw, tx, bank + rng.randint(0, h // 50), int(h * rng.uniform(0.14, 0.24)),
                      prop, rng)
    if "house" in props:
        _stilt_house(draw, int(w * rng.uniform(0.5, 0.84)), bank + h // 70,
                     int(h * rng.uniform(0.1, 0.15)), prop, warm)
    if "boat" in props:
        _boat(draw, int(w * rng.uniform(0.05, 0.55)),
              int(water_top + (bank - water_top) * rng.uniform(0.3, 0.75)),
              int(w * rng.uniform(0.07, 0.13)), prop)
    if "birds" in props:
        _birds(draw, int(w * rng.uniform(0.3, 0.75)), int(h * rng.uniform(0.18, 0.34)),
               int(w * 0.09), rng.randint(3, 6), (*_shift(dark, 0.6), 170), rng)
    if "reeds" in props:
        for _ in range(rng.randint(14, 26)):
            rx = rng.randrange(w)
            rh = int(h * rng.uniform(0.05, 0.11))
            draw.line([rx, bank + h // 80, rx + rng.randint(-6, 6), bank + h // 80 - rh],
                      fill=prop, width=max(1, w // 900))

    # haze + grain + vignette
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    img = ImageEnhance.Contrast(img).enhance(1.08)
    img = ImageEnhance.Color(img).enhance(1.12)
    noise = np.random.default_rng(_seed(prompt, index) + 1).integers(0, 256, (h, w), dtype=np.uint8)
    grain = Image.fromarray(noise, "L").convert("RGB")
    img = Image.blend(img, grain, 0.05)
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).ellipse([-w * 0.25, -h * 0.35, w * 1.25, h * 1.35], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(min(w, h) * 0.12))
    img = Image.composite(img, ImageEnhance.Brightness(img).enhance(0.45), mask)
    return img


def fit_cover(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Scale + centre-crop to exactly `size`."""
    w, h = size
    scale = max(w / img.width, h / img.height)
    img = img.resize((max(w, int(img.width * scale + 0.5)), max(h, int(img.height * scale + 0.5))),
                     Image.LANCZOS)
    left = (img.width - w) // 2
    top = (img.height - h) // 2
    return img.crop((left, top, left + w, top + h))


def _polish(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    img = fit_cover(img.convert("RGB"), size)
    img = ImageEnhance.Color(img).enhance(1.05)
    img = ImageEnhance.Contrast(img).enhance(1.04)
    return img


def provider_name() -> str:
    """Image backend that the current settings resolve to."""
    chosen = (settings.image_provider or "auto").strip().lower()
    if chosen in {"ai", ""}:
        chosen = "auto"
    if chosen not in {"auto", "freellm", "gemini", "procedural"}:
        # "openai" or any leftover value: only free backends exist now.
        chosen = "auto"
    if chosen == "auto":
        if settings.freellm_api_key:
            chosen = "freellm"
        elif settings.gemini_api_key:
            chosen = "gemini"
        else:
            chosen = "procedural"
    if chosen == "gemini" and not settings.gemini_api_key:
        chosen = "procedural"
    return chosen


def model_name() -> str:
    """Model name for the resolved image backend, empty for procedural art."""
    provider = provider_name()
    if provider == "gemini":
        return settings.gemini_image_model
    if provider == "freellm":
        return settings.freellm_image_model or "auto"
    return ""


async def make_scene_image(prompt: str, out_path: Path, size: tuple[int, int],
                           *, index: int = 0, palette=None, style_id: str = "") -> dict:
    """Return {'path', 'source'} where source is the backend name or 'procedural'."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    provider = provider_name()

    if provider in {"freellm", "gemini"}:
        try:
            raw = await (_freellm_image(prompt, size[0], size[1]) if provider == "freellm"
                         else _gemini_image(prompt, size[0], size[1]))
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            _polish(img, size).save(out_path, "JPEG", quality=92)
            return {"path": str(out_path), "source": provider}
        except Exception as exc:  # noqa: BLE001 - fall through to procedural art
            log.warning("image: %s failed (%s), using procedural art", provider, exc)

    art = procedural_art(f"{prompt}::{style_id}", size, palette, index=index)
    _polish(art, size).save(out_path, "JPEG", quality=92)
    return {"path": str(out_path), "source": "procedural"}
