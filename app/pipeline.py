"""End-to-end job pipeline: brief -> script -> art -> narration -> video."""
from __future__ import annotations

import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from . import audio, images, llm, render, subtitles, tts
from .config import ASPECTS, JOBS_DIR, STYLES

LEAD_IN = 0.35
TAIL = 0.45
TITLE_DURATION = 5.0
OUTRO_DURATION = 5.0

Progress = Callable[[str, float, str], None]


@dataclass
class Job:
    id: str
    status: str = "queued"
    stage: str = "queued"
    progress: float = 0.0
    message: str = "Menunggu antrean…"
    story: dict[str, Any] | None = None
    artifacts: dict[str, str] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    config: dict[str, Any] = field(default_factory=dict)

    @property
    def dir(self) -> Path:
        return JOBS_DIR / self.id

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "stage": self.stage,
            "progress": round(self.progress, 1),
            "message": self.message,
            "story": self.story,
            "artifacts": self.artifacts,
            "stats": self.stats,
            "error": self.error,
            "created": self.created,
            "updated": self.updated,
            "config": self.config,
        }


# --------------------------------------------------------------------- helpers

def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int) -> list[str]:
    words, lines, line = text.split(), [], ""
    for word in words:
        candidate = f"{line} {word}".strip()
        if draw.textlength(candidate, font=font) <= width:
            line = candidate
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    candidates = [
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def make_backdrop(base: Image.Image, out: Path, *, blur: int = 6, dim: float = 0.42) -> Path:
    """Darkened, blurred plate used behind the burned-in title text."""
    w, h = base.size
    img = base.convert("RGB").copy().filter(ImageFilter.GaussianBlur(blur))
    img = ImageEnhance.Brightness(img).enhance(dim)
    img = Image.alpha_composite(img.convert("RGBA"), Image.new("RGBA", (w, h), (8, 7, 6, 130)))
    img.convert("RGB").save(out, "JPEG", quality=92)
    return out


def make_outro_card(base: Image.Image, out: Path, lines: tuple[str, str]) -> Path:
    w, h = base.size
    img = base.convert("RGB").filter(ImageFilter.GaussianBlur(9))
    img = ImageEnhance.Brightness(img).enhance(0.30)
    img = Image.alpha_composite(img.convert("RGBA"), Image.new("RGBA", (w, h), (6, 6, 7, 150))).convert("RGB")
    draw = ImageDraw.Draw(img)
    big = _font(int(h * 0.058))
    small = _font(int(h * 0.026), bold=False)
    draw.text((w // 2, int(h * 0.46)), lines[0], font=big, fill=(246, 238, 226), anchor="mm")
    draw.text((w // 2, int(h * 0.55)), lines[1], font=small, fill=(206, 190, 168), anchor="mm")
    img.save(out, "JPEG", quality=92)
    return out


def make_thumbnail(base: Image.Image, title: str, badge: str, out: Path) -> Path:
    w, h = 1280, 720
    img = images.fit_cover(base.convert("RGB"), (w, h))
    img = ImageEnhance.Contrast(img).enhance(1.1)
    img = ImageEnhance.Color(img).enhance(1.15)
    grad = Image.new("L", (1, h))
    for y in range(h):
        grad.putpixel((0, y), int(235 * max(0.0, (y / h - 0.32)) ** 1.3))
    grad = grad.resize((w, h))
    img = Image.composite(Image.new("RGB", (w, h), (6, 6, 8)), img, grad)

    draw = ImageDraw.Draw(img)
    max_width = int(w * 0.86)
    font = _font(78)
    lines = _wrap(draw, title, font, max_width)[:3]
    if len(lines) > 1 and len(lines[-1].split()) == 1:
        head, tail = lines[-2].rsplit(" ", 1)
        lines[-2:] = [head, f"{tail} {lines[-1]}"]
    if len(lines) == 3:
        font = _font(66)
    line_height = int(font.size * 1.22)
    y = h - 70 - line_height * len(lines)
    for line in lines:
        draw.text((64, y), line, font=font, fill=(255, 246, 234),
                  stroke_width=5, stroke_fill=(10, 8, 6))
        y += line_height
    badge_font = _font(34)
    bw = draw.textlength(badge, font=badge_font) + 44
    draw.rounded_rectangle([64, 58, 64 + bw, 58 + 62], radius=31, fill=(176, 108, 48))
    draw.text((64 + bw / 2, 58 + 31), badge, font=badge_font, fill=(255, 248, 238), anchor="mm")
    img.save(out, "JPEG", quality=92)
    return out


def _mood(tone: str) -> str:
    tone = (tone or "").lower()
    if any(w in tone for w in ("tense", "dark", "thriller", "mystery", "horor", "tegang")):
        return "tense"
    if any(w in tone for w in ("hopeful", "inspiring", "uplifting", "harapan", "inspiratif")):
        return "hopeful"
    return "warm"


# --------------------------------------------------------------------- pipeline

async def run_job(job: Job, payload: dict[str, Any], progress: Progress) -> None:
    work = job.dir
    if work.exists():
        shutil.rmtree(work)
    (work / "art").mkdir(parents=True, exist_ok=True)
    (work / "audio").mkdir(parents=True, exist_ok=True)
    (work / "video").mkdir(parents=True, exist_ok=True)

    aspect = payload.get("aspect", "16:9")
    width, height = ASPECTS.get(aspect, ASPECTS["16:9"])["w"], ASPECTS.get(aspect, ASPECTS["16:9"])["h"]
    style = next((s for s in STYLES if s["id"] == payload.get("style")), STYLES[0])
    image_mode = payload.get("image_mode", "ai")
    voice = payload.get("voice", "id-ID-ArdiNeural")
    rate = payload.get("rate", "+0%")
    burn = bool(payload.get("burn_subtitles", True))

    # 1. script ---------------------------------------------------------
    if payload.get("story"):
        story = llm.Story.from_dict(payload["story"])
        progress("script", 8, f"Menggunakan naskah pilihan kamu ({len(story.scenes)} babak).")
    elif (payload.get("script_text") or "").strip():
        progress("script", 4, "Membaca naskah yang kamu tempel…")
        story = llm.parse_manual_script(payload["script_text"], language=payload.get("language", "id"),
                                        style_prompt=style["prompt"])
    else:
        progress("script", 3, "Menulis naskah: struktur cerita, karakter, dan hook per babak…")
        brief = llm.Brief(
            premise=payload["premise"],
            language=payload.get("language", "id"),
            language_label=payload.get("language_label", "Bahasa Indonesia"),
            genre=payload.get("genre", "period family drama"),
            tone=payload.get("tone", "heartwarming, emotional, inspiring"),
            scenes=int(payload.get("scenes", 8)),
            words_per_scene=int(payload.get("words_per_scene", 150)),
            style_prompt=style["prompt"],
            audience=payload.get("audience", "general audience, family friendly"),
        )
        story = llm.generate_story(brief)
    job.story = story.to_dict()
    job.config.update({"aspect": aspect, "style": style["id"], "voice": voice})
    progress("script", 8, f"Naskah siap: “{story.title}” · {len(story.scenes)} babak.")

    # 2. artwork --------------------------------------------------------
    art_paths: list[Path] = []
    sources: set[str] = set()
    for i, scene in enumerate(story.scenes):
        prompt = ", ".join(filter(None, [
            scene.get("image_prompt", ""), story.characters, story.visual_style, style["prompt"],
            "cinematic composition, film still, 35mm, highly detailed, no text, no watermark",
        ]))
        out = work / "art" / f"scene_{i + 1:02d}.jpg"
        if image_mode == "procedural":
            art = images.procedural_art(prompt, (width, height), style["palette"])
            images._polish(art, (width, height)).save(out, "JPEG", quality=92)
            result = {"path": str(out), "source": "procedural"}
        else:
            result = await images.make_scene_image(prompt, out, (width, height), index=i,
                                                   palette=style["palette"], style_id=style["id"])
        sources.add(result["source"])
        art_paths.append(Path(result["path"]))
        pct = 8 + (i + 1) / len(story.scenes) * 40
        progress("art", pct, f"Visual babak {i + 1}/{len(story.scenes)} siap "
                             f"({'AI' if result['source'] != 'procedural' else 'latar sinematik'}).")

    # 3. narration ------------------------------------------------------
    narrations: list[dict] = []
    for i, scene in enumerate(story.scenes):
        out = work / "audio" / f"narr_{i + 1:02d}.mp3"
        info = await tts.synthesize(scene["narration"], voice, out, rate=rate)
        narrations.append(info)
        progress("voice", 48 + (i + 1) / len(story.scenes) * 20,
                 f"Narasi babak {i + 1}/{len(story.scenes)} · {info['duration']:.0f} detik.")

    # 4. scene videos ---------------------------------------------------
    title_img = make_backdrop(Image.open(art_paths[0]), work / "art" / "title.jpg")
    outro_img = make_outro_card(Image.open(art_paths[-1]), work / "art" / "outro.jpg",
                                ("Terima kasih sudah menonton", "Subscribe untuk cerita berikutnya"))

    parts: list[Path] = []
    title_part = work / "video" / "00_title.mp4"
    render.render_still(title_img, title_part, TITLE_DURATION, width=width, height=height, index=1)
    parts.append(title_part)

    cues: list[dict] = []
    chapters: list[dict] = []
    audio_files: list[Path] = [audio.silence(TITLE_DURATION, work / "audio" / "sil_000.wav")]

    cursor = TITLE_DURATION
    for i, (scene, narration, art) in enumerate(zip(story.scenes, narrations, art_paths)):
        scene_dur = LEAD_IN + narration["duration"] + TAIL
        part = work / "video" / f"{i + 1:02d}_scene.mp4"
        render.render_still(art, part, scene_dur, width=width, height=height, index=i)
        parts.append(part)

        offset = cursor + LEAD_IN
        for word in narration["words"]:
            cues.append({"start": word["start"] + offset, "end": word["end"] + offset,
                         "text": word["text"]})
        chapters.append({"start": cursor, "text": scene["heading"]})
        audio_files.append(audio.silence(LEAD_IN, work / "audio" / f"lead_{i + 1:02d}.wav"))
        audio_files.append(audio.to_wav(Path(narration["path"]), work / "audio" / f"narr_{i + 1:02d}.wav"))
        audio_files.append(audio.silence(TAIL, work / "audio" / f"tail_{i + 1:02d}.wav"))
        cursor += scene_dur
        progress("scenes", 68 + (i + 1) / len(story.scenes) * 20,
                 f"Merender babak {i + 1}/{len(story.scenes)} ({scene_dur:.0f} detik).")

    outro_part = work / "video" / "99_outro.mp4"
    render.render_still(outro_img, outro_part, OUTRO_DURATION, width=width, height=height, index=3)
    parts.append(outro_part)
    audio_files.append(audio.silence(OUTRO_DURATION, work / "audio" / "sil_outro.wav"))

    total_duration = cursor + OUTRO_DURATION
    progress("scenes", 89, f"Menggabungkan {len(parts)} segmen video…")

    # 5. assemble -------------------------------------------------------
    silent = render.concat_videos(parts, work / "video" / "timeline.mp4")
    narration_wav = audio.concat_wavs(audio_files, work / "audio" / "narration.wav")
    music = audio.make_music(total_duration, work / "audio" / "music.wav",
                             mood=_mood(payload.get("tone", "")))
    progress("mix", 92, "Menulis subtitle, menyusun musik, dan melakukan mixing audio…")

    cues = subtitles.build_cues(cues)
    ass = subtitles.build_ass(work / "subtitles.ass", cues=cues, chapters=chapters,
                              title_card={"start": 0.3, "end": TITLE_DURATION - 0.2,
                                          "title": story.title,
                                          "subtitle": story.logline or "Cerita orisinal"},
                              width=width, height=height,
                              kicker="CERITA ORISINAL" if story.language == "id" else "AN ORIGINAL STORY")
    subtitles.build_srt(work / "subtitles.srt", cues)
    if not burn:
        (work / "subtitles.ass").unlink(missing_ok=True)

    video = work / "video.mp4"
    render.finalize(silent, narration_wav, music, ass, video,
                    duration=total_duration, burn=burn, workdir=work)
    progress("mix", 97, "Menghasilkan thumbnail dan metadata YouTube…")

    # 6. extras ---------------------------------------------------------
    make_thumbnail(Image.open(art_paths[0]), story.title,
                           "STORY RECAP" if payload.get("language", "id") == "en" else "CERITA PENUH", work / "thumbnail.jpg")
    timings = [{"start": c["start"], "end": c["start"] + LEAD_IN + n["duration"] + TAIL}
               for c, n in zip(chapters, narrations)]
    description = llm.write_description(story, timings, language=payload.get("language", "id"))
    (work / "description.txt").write_text(description, encoding="utf-8")

    info = render.probe(video)
    meta = {
        "title": story.title,
        "logline": story.logline,
        "description": description,
        "tags": story.tags,
        "hashtags": story.hashtags,
        "duration_seconds": info["duration"],
        "scenes": len(story.scenes),
        "resolution": f"{info['width']}x{info['height']}",
        "image_sources": sorted(sources),
        "chapters": timings,
    }
    (work / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    job.artifacts = {
        "video": "video.mp4",
        "thumbnail": "thumbnail.jpg",
        "subtitles_srt": "subtitles.srt",
        "description": "description.txt",
        "metadata": "metadata.json",
        "music": "audio/music.wav",
    }
    job.stats = {
        "duration": round(info["duration"], 1),
        "size_mb": round(info["size"] / 1_048_576, 2),
        "resolution": f"{info['width']}x{info['height']}",
        "scenes": len(story.scenes),
        "image_sources": sorted(sources),
    }
    progress("done", 100, f"Selesai · {info['duration'] / 60:.1f} menit · {job.stats['size_mb']} MB")
