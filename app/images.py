"""Scene artwork: AI image generation with a deterministic procedural fallback."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import random
import threading
import re
import time
from pathlib import Path
from urllib.parse import quote

import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageEnhance

from .config import settings


class _RateGate:
    """Pollinations' free tier allows one image every ~45s per IP.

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


async def _pollinations(prompt: str, width: int, height: int, seed: int) -> bytes:
    params = {
        "width": width,
        "height": height,
        "seed": seed,
        "nologo": "true",
        "model": "flux",
    }
    headers = {}
    if settings.pollinations_token:
        headers["Authorization"] = f"Bearer {settings.pollinations_token}"
    url = "https://image.pollinations.ai/prompt/" + quote(prompt[:900], safe="")
    last = "unknown error"
    for attempt in range(4):
        _gate.wait()
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(150, connect=15),
                                         follow_redirects=True) as client:
                resp = await client.get(url, params=params, headers=headers)
            if resp.status_code == 200 and len(resp.content) > 8000:
                return resp.content
            last = f"HTTP {resp.status_code}: {resp.text[:160]}"
            if resp.status_code in (402, 429):
                await asyncio.sleep(_retry_after(resp.text) + 3)
                continue
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
            await asyncio.sleep(5 + attempt * 5)
    raise RuntimeError(f"Pollinations image failed ({last})")


def _retry_after(body: str) -> float:
    match = re.search(r"retry after (\d+(?:\.\d+)?)s", body, re.IGNORECASE)
    return float(match.group(1)) if match else 20.0


async def _openai_image(prompt: str, width: int, height: int) -> bytes:
    size = "1792x1024" if width >= height else "1024x1792"
    payload = {"model": settings.image_model, "prompt": prompt[:3800], "size": size, "n": 1}
    headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
    async with httpx.AsyncClient(timeout=300) as client:
        resp = await client.post(
            settings.openai_base_url.rstrip("/") + "/images/generations",
            json=payload, headers=headers,
        )
    resp.raise_for_status()
    item = resp.json()["data"][0]
    if item.get("b64_json"):
        return base64.b64decode(item["b64_json"])
    async with httpx.AsyncClient(timeout=180) as client:
        return (await client.get(item["url"])).content


def _gradient(size: tuple[int, int], top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    w, h = size
    base = Image.new("RGB", (1, h))
    px = base.load()
    for y in range(h):
        t = y / max(h - 1, 1)
        px[0, y] = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
    return base.resize((w, h), Image.BICUBIC)


def procedural_art(prompt: str, size: tuple[int, int], palette: list[tuple[int, int, int]] | None = None) -> Image.Image:
    """Paint an abstract cinematic backdrop that always succeeds offline."""
    w, h = size
    rng = random.Random(_seed(prompt, 0))
    palette = palette or [(18, 24, 34), (54, 66, 84), (186, 150, 96)]
    dark, mid, warm = palette

    img = _gradient(size, tuple(min(255, c + 18) for c in mid), dark)
    draw = ImageDraw.Draw(img, "RGBA")

    # sun / moon glow
    cx, cy = int(w * rng.uniform(0.25, 0.75)), int(h * rng.uniform(0.18, 0.42))
    radius = int(h * rng.uniform(0.10, 0.20))
    for r in range(radius, 0, -max(1, radius // 26)):
        alpha = int(60 * (1 - r / radius) ** 2)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*warm, alpha))
    draw.ellipse([cx - radius // 3, cy - radius // 3, cx + radius // 3, cy + radius // 3],
                 fill=(*[min(255, c + 70) for c in warm], 210))

    # layered hills / city silhouettes
    horizon = int(h * rng.uniform(0.55, 0.68))
    layers = 4
    for layer in range(layers):
        shade = tuple(int(c * (0.55 - layer * 0.11)) for c in mid)
        points = [(0, h)]
        step = max(18, w // rng.randint(9, 16))
        base_y = horizon + int(layer * h * 0.045)
        for x in range(0, w + step, step):
            points.append((x, base_y - int(rng.uniform(0, h * 0.09) * (1 - layer / layers))))
        points.append((w, h))
        draw.polygon(points, fill=(*shade, 235))

    # water reflection band
    water_top = horizon + int(h * 0.11)
    draw.rectangle([0, water_top, w, h], fill=(*[int(c * 0.5) for c in dark], 200))
    for i in range(70):
        y = water_top + int((h - water_top) * rng.random() ** 1.6)
        length = int(w * rng.uniform(0.03, 0.22))
        x = int(rng.uniform(0, w - length))
        alpha = int(90 * (1 - (y - water_top) / max(h - water_top, 1)))
        draw.line([x, y, x + length, y], fill=(*warm, max(0, alpha)), width=1)

    # haze + grain + vignette
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    img = ImageEnhance.Contrast(img).enhance(1.08)
    img = ImageEnhance.Color(img).enhance(1.12)
    grain = Image.effect_noise(size, 16).convert("L").convert("RGB")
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


def _trim_watermark(img: Image.Image) -> Image.Image:
    """Pollinations stamps a logo in the bottom-right corner of free renders."""
    w, h = img.size
    return img.crop((0, 0, w, int(h * 0.935)))


def _polish(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    img = fit_cover(img.convert("RGB"), size)
    img = ImageEnhance.Color(img).enhance(1.05)
    img = ImageEnhance.Contrast(img).enhance(1.04)
    return img


async def make_scene_image(prompt: str, out_path: Path, size: tuple[int, int],
                           *, index: int = 0, palette=None, style_id: str = "") -> dict:
    """Return {'path', 'source'} where source is 'ai' or 'procedural'."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    provider = settings.image_provider
    if provider == "auto":
        provider = "openai" if settings.openai_api_key else "pollinations"

    if provider in {"pollinations", "openai"}:
        try:
            raw = (await _openai_image(prompt, *size) if provider == "openai"
                   else await _pollinations(prompt, size[0], size[1], _seed(prompt, index)))
            img = _trim_watermark(Image.open(io.BytesIO(raw)).convert("RGB"))
            _polish(img, size).save(out_path, "JPEG", quality=92)
            return {"path": str(out_path), "source": provider}
        except Exception:  # noqa: BLE001 - fall through to procedural art
            pass

    art = procedural_art(f"{prompt}::{style_id}", size, palette)
    _polish(art, size).save(out_path, "JPEG", quality=92)
    return {"path": str(out_path), "source": "procedural"}
