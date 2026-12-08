"""Script writing: turns a short brief into a scene-by-scene narrated story."""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from .config import settings

WORDS_PER_MINUTE = 155
BATCH = 3


class ScriptError(RuntimeError):
    pass


@dataclass
class Brief:
    premise: str
    language: str = "id"
    language_label: str = "Bahasa Indonesia"
    genre: str = "period family drama"
    tone: str = "heartwarming, emotional, inspiring"
    scenes: int = 8
    words_per_scene: int = 150
    style_prompt: str = ""
    audience: str = "general audience, family friendly"


@dataclass
class Story:
    title: str
    logline: str
    visual_style: str
    characters: str
    scenes: list[dict[str, Any]]
    hashtags: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    language: str = "id"

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "logline": self.logline,
            "visual_style": self.visual_style,
            "characters": self.characters,
            "scenes": self.scenes,
            "hashtags": self.hashtags,
            "tags": self.tags,
            "language": self.language,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Story":
        return cls(
            title=data.get("title", "Untitled Story"),
            logline=data.get("logline", ""),
            visual_style=data.get("visual_style", ""),
            characters=data.get("characters", ""),
            scenes=data.get("scenes", []),
            hashtags=data.get("hashtags", []),
            tags=data.get("tags", []),
            language=data.get("language", "id"),
        )


# --------------------------------------------------------------------- LLM transport

def _provider() -> str:
    if settings.llm_provider != "auto":
        return settings.llm_provider
    if settings.openai_api_key:
        return "openai"
    return "pollinations"


def _chat(messages: list[dict[str, str]], *, temperature: float = 0.9,
          max_tokens: int = 4000, retries: int = 3) -> str:
    provider = _provider()
    if provider == "offline":
        raise ScriptError("LLM offline: paste your own script instead of a brief.")

    if provider == "openai":
        url = settings.openai_base_url.rstrip("/") + "/chat/completions"
        headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
        model = settings.llm_model if settings.llm_model != "openai-fast" else "gpt-4o-mini"
    else:
        url = settings.llm_base_url
        headers = {"Authorization": f"Bearer {settings.pollinations_token}"} if settings.pollinations_token else {}
        model = settings.llm_model

    payload = {"model": model, "messages": messages,
               "temperature": temperature, "max_tokens": max_tokens}

    last_error = ""
    for attempt in range(retries):
        try:
            with httpx.Client(timeout=300) as client:
                resp = client.post(url, json=payload, headers=headers)
            if resp.status_code == 429:
                time.sleep(8 + attempt * 8)
                continue
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
        except Exception as exc:  # noqa: BLE001 - surfaced to the user as a job error
            last_error = f"{type(exc).__name__}: {exc}"
            time.sleep(3 + attempt * 4)
    raise ScriptError(f"LLM request failed: {last_error}")


# --------------------------------------------------------------------- JSON helpers

def _close_json(raw: str) -> str:
    """Close brackets left open by a truncated model answer, cutting the broken tail."""
    raw = raw.rstrip()
    last = max(raw.rfind("}"), raw.rfind("]"))
    if last == -1:
        raise ScriptError("The model returned no usable JSON.")
    raw = raw[: last + 1]

    stack: list[str] = []
    in_str = esc = False
    for ch in raw:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]" and stack:
            stack.pop()
    closing = "".join("]" if b == "[" else "}" for b in reversed(stack))
    return raw + closing


def _extract_json(text: str) -> dict[str, Any]:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    start = text.find("{")
    if start == -1:
        raise ScriptError("The model did not return JSON.")
    body = text[start:]
    for candidate in (body, _close_json(body)):
        try:
            return json.loads(re.sub(r",\s*([}\]])", r"\1", candidate))
        except json.JSONDecodeError:
            continue
    raise ScriptError("Could not parse the script JSON returned by the model.")


def _words(text: str) -> int:
    return len(re.findall(r"[\w'’-]+", text or ""))


# --------------------------------------------------------------------- prompts

SYSTEM = (
    "You are a senior screenwriter for a long-form narrated story channel "
    "(the 'story recap' / 'film recap' genre). You write gripping, family-friendly, "
    "emotionally engaging stories with strong hooks and clean spoken narration. "
    "You always answer with a single valid JSON object and nothing else."
)


def _outline_prompt(brief: Brief) -> str:
    return f"""Design the full story for a {brief.genre} narrated video.

Premise: {brief.premise}
Narration language: {brief.language_label} ({brief.language})
Tone: {brief.tone}
Audience: {brief.audience}
Number of chapters: {brief.scenes}

Rules:
- Original fiction only. No real people, no existing films or books.
- Every chapter must advance the plot and end on a hook.
- Keep names, ages and relationships consistent.
- image_prompt is in English: one cinematic frame with the recurring characters,
  their clothing, the location and the lighting, ending with
  "no text, no watermark, no letters".
- Title: max 70 characters, curiosity driven. Logline: one sentence.
- hashtags: 6-10 tags starting with #. tags: 8-12 plain keywords.

Return ONLY this JSON:
{{"title":"...","logline":"...",
  "visual_style":"one paragraph describing the consistent art direction of every frame",
  "characters":"one paragraph describing each recurring character's age, look and clothing",
  "chapters":[{{"heading":"short chapter title","summary":"1-2 sentences of what happens","image_prompt":"..."}}],
  "hashtags":["#tag"],"tags":["keyword"]}}"""


def _scenes_prompt(brief: Brief, bible: dict[str, Any], chapters: list[dict[str, Any]],
                   previous_tail: str) -> str:
    listing = "\n".join(
        f'{i + 1}. {ch.get("heading", "")} — {ch.get("summary", "")}'
        for i, ch in enumerate(chapters)
    )
    return f"""Write the spoken narration for these chapters of the story.

Title: {bible.get('title', '')}
Logline: {bible.get('logline', '')}
Characters: {bible.get('characters', '')}
Chapters to write:
{listing}

Previous narration (for continuity, do not repeat it):
{previous_tail or '(this is the opening)'}

Rules:
- Language: {brief.language_label} ({brief.language}).
- About {brief.words_per_scene} words per chapter, present tense, spoken prose.
- Short sentences. No stage directions, no camera directions, no headings inside the
  narration, no lists, no markdown, no "welcome back".
- Each chapter ends with a hook or an emotional beat that pulls the viewer forward.
- image_prompt: English, one cinematic frame, recurring characters and clothing,
  location, lighting, ending with "no text, no watermark, no letters".

Return ONLY this JSON, one entry per chapter and in the same order:
{{"scenes":[{{"heading":"...","narration":"...","image_prompt":"..."}}]}}"""


# --------------------------------------------------------------------- public API

def generate_story(brief: Brief) -> Story:
    bible = _extract_json(_chat([
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": _outline_prompt(brief)},
    ], temperature=0.85, max_tokens=6000))

    chapters = [c for c in bible.get("chapters", []) if isinstance(c, dict)]
    if not chapters:
        raise ScriptError("The script writer returned no chapters. Try again or paste a script.")
    chapters = chapters[: brief.scenes]

    scenes: list[dict[str, Any]] = []
    previous_tail = ""
    for start in range(0, len(chapters), BATCH):
        batch = chapters[start:start + BATCH]
        scenes.extend(_write_batch(brief, bible, batch, previous_tail))
        if scenes:
            previous_tail = scenes[-1]["narration"][-600:]

    for i, scene in enumerate(scenes, 1):
        heading = re.sub(r"^chapter\s*\d+\s*[-–:.]?\s*", "", scene.get("heading", ""), flags=re.I)
        scene["heading"] = f"Chapter {i} · {heading.strip()}" if heading.strip() else f"Chapter {i}"
        scene["narration"] = re.sub(r"\s+", " ", scene.get("narration", "")).strip()
        scene.setdefault("image_prompt", scene["narration"][:280])

    scenes = [s for s in scenes if s["narration"]]
    if not scenes:
        raise ScriptError("The script writer returned empty narration. Try again.")

    _top_up(scenes, brief)

    return Story(
        title=(bible.get("title") or brief.premise[:60]).strip(),
        logline=(bible.get("logline") or "").strip(),
        visual_style=(bible.get("visual_style") or brief.style_prompt).strip(),
        characters=(bible.get("characters") or "").strip(),
        scenes=scenes,
        hashtags=[h for h in bible.get("hashtags", []) if isinstance(h, str)][:10],
        tags=[t for t in bible.get("tags", []) if isinstance(t, str)][:12],
        language=brief.language,
    )


def _top_up(scenes: list[dict[str, Any]], brief: Brief) -> None:
    """Extend chapters the model wrote too short, so the runtime matches the request."""
    target = brief.words_per_scene
    for scene in [s for s in scenes if _words(s["narration"]) < target * 0.62][:4]:
        prompt = f"""Continue this chapter's narration in {brief.language_label} until it reaches
about {target} words. Keep the same voice, tense and characters. Do not repeat what is
already written, do not summarise, do not add headings: write the next beats of the scene.

Chapter: {scene.get('heading', '')}
Narration so far:
{scene['narration']}

Return ONLY JSON: {{"narration":"the full narration from the beginning, now about {target} words"}}"""
        try:
            data = _extract_json(_chat([
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": prompt},
            ], temperature=0.9, max_tokens=3000))
            longer = re.sub(r"\s+", " ", (data.get("narration") or "")).strip()
            if _words(longer) > _words(scene["narration"]):
                scene["narration"] = longer
        except Exception:  # noqa: BLE001 - keep the shorter chapter rather than fail
            continue


def _write_batch(brief: Brief, bible: dict[str, Any], batch: list[dict[str, Any]],
                 previous_tail: str) -> list[dict[str, Any]]:
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": _scenes_prompt(brief, bible, batch, previous_tail)},
    ]
    try:
        data = _extract_json(_chat(messages, temperature=0.9,
                                   max_tokens=min(16000, 500 + len(batch) * brief.words_per_scene * 6)))
        got = [s for s in data.get("scenes", []) if isinstance(s, dict)]
    except ScriptError:
        got = []

    if len(got) < len(batch):
        # ask for the missing chapters one by one so the video never loses a beat
        for index in range(len(got), len(batch)):
            chapter = batch[index]
            try:
                single = _extract_json(_chat([
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": _scenes_prompt(brief, bible, [chapter], previous_tail)},
                ], temperature=0.9, max_tokens=2500))
                extra = [s for s in single.get("scenes", []) if isinstance(s, dict)]
                if extra:
                    got.append(extra[0])
            except Exception:  # noqa: BLE001 - a thin chapter beats a failed job
                got.append({
                    "heading": chapter.get("heading", ""),
                    "narration": chapter.get("summary", ""),
                    "image_prompt": chapter.get("image_prompt", ""),
                })

    for scene, chapter in zip(got, batch):
        scene.setdefault("heading", chapter.get("heading", ""))
        if not scene.get("image_prompt"):
            scene["image_prompt"] = chapter.get("image_prompt", "")
    return got[: len(batch)]


def parse_manual_script(text: str, *, language: str = "id", style_prompt: str = "") -> Story:
    """Build a story from pasted text: blocks separated by a line of '---'."""
    blocks = [b.strip() for b in re.split(r"\n\s*-{3,}\s*\n", text) if b.strip()]
    if len(blocks) < 2:
        blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
    if not blocks:
        raise ScriptError("The pasted script is empty.")

    scenes = []
    for i, block in enumerate(blocks, 1):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        heading = lines[0] if len(lines[0]) <= 80 and len(lines) > 1 else ""
        body = "\n".join(lines[1:]) if heading else block
        body = re.sub(r"\s+", " ", body).strip()
        scenes.append({
            "heading": f"Chapter {i} · {heading.lstrip('# ').strip() or 'Story'}",
            "narration": body,
            "image_prompt": f"cinematic scene: {body[:280]}",
        })
    title = scenes[0]["heading"].split("·", 1)[-1].strip() or "Untitled Story"
    return Story(
        title=title[:70],
        logline=scenes[0]["narration"][:180],
        visual_style=style_prompt or "cinematic, warm light, highly detailed",
        characters="",
        scenes=scenes,
        language=language,
    )


def write_description(story: Story, timings: list[dict[str, Any]], *, language: str = "id") -> str:
    """YouTube-style description with chapter timestamps."""
    def stamp(seconds: float) -> str:
        seconds = int(seconds)
        h, rem = divmod(seconds, 3600)
        m, s = divmod(rem, 60)
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

    chapters = "\n".join(
        f"{stamp(t['start'])} - {scene['heading']}"
        for scene, t in zip(story.scenes, timings)
    )
    tags = " ".join(story.hashtags) if story.hashtags else "#storyrecap #familydrama"
    if language == "id":
        intro = (
            f"{story.title}\n\n{story.logline}\n\n"
            "Nonton sampai habis ya, dan tulis di komentar momen mana yang paling menyentuh hati kamu.\n\n"
            "⚠️ Cerita ini fiksi orisinal. Semua karakter dan peristiwa adalah rekaan.\n"
        )
        outro = "\n\n🔔 Subscribe untuk cerita baru setiap hari.\n"
    else:
        intro = (
            f"{story.title}\n\n{story.logline}\n\n"
            "Watch until the end, and tell us in the comments which moment moved you the most.\n\n"
            "⚠️ This is an original work of fiction. All characters and events are invented.\n"
        )
        outro = "\n\n🔔 Subscribe for a new story every day.\n"
    return f"{intro}\nCHAPTERS\n{chapters}\n{outro}\n{tags}\n"
