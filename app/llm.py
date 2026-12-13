"""Script writing: turns a short brief into a scene-by-scene narrated story."""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import httpx

from .config import settings

log = logging.getLogger(__name__)

WORDS_PER_MINUTE = 155
BATCH = 3  # chapters per request; shorter batches keep long narrations from truncating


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
    outline: list[str] = field(default_factory=list)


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

PROVIDERS = ("pollinations", "offline")


def _provider() -> str:
    chosen = (settings.llm_provider or "pollinations").strip().lower()
    if chosen in {"", "auto", "ai"}:
        chosen = "pollinations"
    if chosen not in PROVIDERS:
        # e.g. a leftover LLM_PROVIDER=openai: no paid backend is wired up any more.
        log.warning("llm: provider %r bukan penyedia gratis tanpa kunci, memakai pollinations",
                    chosen)
        chosen = "pollinations"
    return chosen


_POLLINATIONS = {"checked": 0.0, "state": "ok"}


def pollinations_status() -> str:
    """Probe the anonymous text endpoint at most once every 30 s.

    Pollinations needs no key, so a reachable `/models` is the whole readiness
    check. A failed probe only means the free tier is busy or the machine is
    offline; the request path retries anyway, so this state is advisory.
    """
    if _provider() == "offline":
        return "ok"
    now = time.time()
    if now - _POLLINATIONS["checked"] < 30:
        return str(_POLLINATIONS["state"])
    state = "down"
    try:
        with httpx.Client(timeout=4.0) as client:
            if client.get(settings.pollinations_models_url).status_code == 200:
                state = "ok"
    except Exception:  # noqa: BLE001 - offline or slow: the request path retries anyway
        state = "down"
    _POLLINATIONS["state"] = state
    _POLLINATIONS["checked"] = now
    return state


_LAST_PROVIDER = {"name": ""}


def provider_name() -> str:
    """Script backend that the current settings resolve to."""
    return _provider()


def active_provider() -> str:
    """Provider that answered the most recent request ('' before the first call)."""
    return _LAST_PROVIDER["name"]


def provider_state() -> str:
    """Readiness of the configured provider: `ok` or `down` (probe cached 30 s)."""
    return pollinations_status()


def provider_ready() -> bool:
    """Whether the configured provider answers right now."""
    return provider_state() == "ok"


def provider_base() -> str | None:
    """Endpoint the configured provider talks to, for error messages and tooltips."""
    return settings.pollinations_text_url if _provider() == "pollinations" else None


def provider_chain() -> list[str]:
    """Providers to try in order: the configured one, then the fallback."""
    chain = [_provider()]
    fallback = settings.llm_fallback.strip().lower()
    if fallback and fallback not in chain and fallback in PROVIDERS:
        chain.append(fallback)
    return chain


def model_name() -> str:
    return settings.pollinations_model if _provider() == "pollinations" else ""


# 402 is the anonymous Pollinations free-limit reply; it carries the wait in the body.
BUSY_STATUSES = {402, 429, 500, 502, 503, 504}

_BUSY_HINTS = {
    402: "batas gratis Pollinations terpakai",
    429: "batas gratis Pollinations terpakai",
    500: "layanan Pollinations bermasalah",
    502: "layanan Pollinations tidak merespons",
    503: "layanan Pollinations sedang sibuk",
    504: "layanan Pollinations timeout",
}


def _models(provider: str) -> list[str]:
    """Models to try in order; the free tier occasionally drops or drains one."""
    if provider != "pollinations":
        return []
    models = [settings.pollinations_model]
    models += [m.strip() for m in settings.pollinations_models.split(",") if m.strip()]
    return list(dict.fromkeys(models))


def _request_spec(provider: str, model: str, messages: list[dict[str, str]],
                  temperature: float, max_tokens: int) -> tuple[str, dict[str, str], dict[str, Any]]:
    if provider == "offline":
        raise ScriptError("LLM offline: tempel naskah sendiri, bukan premis.")
    # Pollinations speaks OpenAI Chat Completions and needs no credentials.
    headers = {"Content-Type": "application/json"}
    payload = {"model": model, "messages": messages,
               "temperature": temperature, "max_tokens": max_tokens}
    return settings.pollinations_text_url, headers, payload


_PERMANENT_HINTS = ("insufficient_quota", "credit_balance_exhausted", "invalid_api_key",
                    "billing_hard_limit_reached", "account_deactivated", "quota")

_KEY_STATUSES = {401, 403}  # a rejected key fails on every model, so do not switch


def _permanent(resp: httpx.Response) -> bool:
    """Errors that will not clear by retrying the same provider."""
    if resp.status_code in {401, 403}:
        return True
    body = resp.text.lower()
    return any(hint in body for hint in _PERMANENT_HINTS)


def _busy_error(code: int | str, detail: str = "", provider: str = "") -> ScriptError:
    hint = _BUSY_HINTS.get(code, "permintaan ke Pollinations gagal") if isinstance(code, int) else \
        "Pollinations tidak bisa dihubungi"
    message = (f"Penulis naskah gagal: {hint}"
               + (f" (HTTP {code})" if code else "")
               + ". Pollinations gratis dan tanpa kunci, tetapi membatasi satu balasan "
                 "tiap 45 detik; tunggu sebentar lalu coba lagi.")
    if detail:
        message += f" Detail: {detail[:160]}"
    return ScriptError(message)


def _sleep_for(resp: httpx.Response, attempt: int) -> float:
    """The free tier answers 402 with "Retry after 35s" in the body, not a header."""
    retry_after = resp.headers.get("retry-after", "")
    if retry_after.replace(".", "", 1).isdigit():
        return min(float(retry_after), 60)
    match = re.search(r"retry after (\d+(?:\.\d+)?)\s*s", resp.text, re.IGNORECASE)
    if match:
        return min(float(match.group(1)) + 2, 70)
    return min(6 * 2 ** attempt, 45)


def _chat(messages: list[dict[str, str]], *, temperature: float = 0.9,
          max_tokens: int = 4000, retries: int = 5) -> str:
    chain = provider_chain()
    last_error: ScriptError | None = None
    for index, provider in enumerate(chain):
        try:
            return _chat_with(provider, messages, temperature=temperature,
                              max_tokens=max_tokens, retries=retries)
        except ScriptError as exc:
            last_error = exc
            if index + 1 < len(chain):
                log.warning("llm: %s tidak bisa dipakai (%s); beralih ke %s",
                            provider, str(exc)[:140], chain[index + 1])
    raise last_error or ScriptError("Penulis naskah tidak tersedia.")


def _chat_with(provider: str, messages: list[dict[str, str]], *, temperature: float = 0.9,
               max_tokens: int = 4000, retries: int = 5) -> str:
    if provider == "offline":
        raise ScriptError("LLM offline: tempel naskah sendiri, bukan premis.")
    busy = BUSY_STATUSES

    last_code: int | str = ""
    last_detail = ""
    models = _models(provider)
    for position, model in enumerate(models):
        # A rejected key fails on every model, so stop at once; anything else may
        # be specific to this model and is worth retrying with the next one.
        can_switch = position + 1 < len(models)
        url, headers, payload = _request_spec(provider, model, messages, temperature, max_tokens)
        for attempt in range(retries):
            try:
                with httpx.Client(timeout=300) as client:
                    resp = client.post(url, json=payload, headers=headers)
                if resp.status_code in busy:
                    if _permanent(resp):
                        log.warning("llm: %s menolak permanen (HTTP %s): %s",
                                    provider, resp.status_code, resp.text[:160])
                        if can_switch and resp.status_code not in _KEY_STATUSES:
                            last_code, last_detail = resp.status_code, resp.text[:200]
                            break
                        raise _busy_error(resp.status_code, resp.text, provider)
                    delay = _sleep_for(resp, attempt)
                    log.warning("llm: %s HTTP %s, retrying in %.0fs (attempt %s/%s)",
                                model, resp.status_code, delay, attempt + 1, retries)
                    last_code, last_detail = resp.status_code, resp.text[:200]
                    time.sleep(delay)
                    continue
                if resp.status_code >= 400:
                    if can_switch and resp.status_code not in _KEY_STATUSES:
                        log.warning("llm: %s tidak bisa dipakai (HTTP %s); mencoba %s",
                                    model, resp.status_code, models[position + 1])
                        last_code, last_detail = resp.status_code, resp.text[:200]
                        break
                    raise _busy_error(resp.status_code, resp.text, provider)
                data = resp.json()
                _LAST_PROVIDER["name"] = provider
                return data["choices"][0]["message"]["content"]
            except ScriptError:
                raise
            except Exception as exc:  # noqa: BLE001 - surfaced to the user as a job error
                last_code, last_detail = "", f"{type(exc).__name__}: {exc}"
                log.warning("llm: %s transport error: %s", model, exc)
                time.sleep(min(4 + attempt * 5, 20))
    raise _busy_error(last_code, last_detail, provider)


# --------------------------------------------------------------------- JSON helpers

def _scan(raw: str) -> tuple[list[str], bool, int]:
    """Return the open brackets, whether a string is still open, and the last safe cut."""
    stack: list[str] = []
    in_str = esc = False
    safe = 0
    for index, ch in enumerate(raw):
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
        elif ch in "}]":
            if stack:
                stack.pop()
            if ch == "}" and stack:
                safe = index + 1
    return stack, in_str, safe


def _balance(raw: str) -> str:
    """Fix mismatched closers: drop orphans, close the arrays the model forgot."""
    out: list[str] = []
    stack: list[str] = []
    in_str = esc = False
    for ch in raw:
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]":
            want = "{" if ch == "}" else "["
            while stack and stack[-1] != want:
                out.append("]" if stack.pop() == "[" else "}")
            if not stack:
                continue
            stack.pop()
        out.append(ch)
    closing = "".join("]" if bracket == "[" else "}" for bracket in reversed(stack))
    return "".join(out) + closing


def _close_json(raw: str) -> str:
    """Repair JSON cut short by a token limit: drop the half-written tail, close brackets."""
    raw = raw.rstrip()
    stack, in_str, safe = _scan(raw)
    if in_str:
        if not safe:
            raise ScriptError("The model returned no usable JSON.")
        raw = raw[:safe]
        stack, _, _ = _scan(raw)
    closing = "".join("]" if bracket == "[" else "}" for bracket in reversed(stack))
    return re.sub(r",\s*$", "", raw) + closing


def _loads(candidate: str) -> dict[str, Any] | None:
    cleaned = re.sub(r",\s*([}\]])", r"\1", candidate)
    for kwargs in ({}, {"strict": False}):
        try:
            data = json.loads(cleaned, **kwargs)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data
    try:  # models sometimes append one closing bracket too many
        data, _ = json.JSONDecoder().raw_decode(cleaned)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _closed(body: str) -> str:
    try:
        return _close_json(body)
    except ScriptError:
        return body


def _extract_json(text: str) -> dict[str, Any]:
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    starts = [match.start() for match in re.finditer(r"\{", text)][:8]
    if not starts:
        raise ScriptError("The model did not return JSON.")
    for start in starts:
        body = text[start:]
        for repair in (_loads, lambda b: _loads(_closed(b)),
                       lambda b: _loads(_balance(_closed(b)))):
            data = repair(body)
            if data is not None and data:
                return data
    log.warning("json: unparsable answer (%s chars): %s … %s", len(text),
                text[:200].replace("\n", " "), text[-200:].replace("\n", " "))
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


def _reference_block(brief: Brief) -> str:
    """Chapter beats copied from a reference video, used as a structural template."""
    beats = [beat.strip() for beat in brief.outline if beat.strip()][: brief.scenes]
    if not beats:
        return ""
    listing = "\n".join(f"{i + 1}. {beat}" for i, beat in enumerate(beats))
    return (f"\n\nBeat sheet borrowed from a proven long-form recap; keep this escalation and "
            f"rewrite each beat for the premise above:\n{listing}")


def _outline_prompt(brief: Brief) -> str:
    return f"""Design the full story for a {brief.genre} narrated video.

Premise: {brief.premise}
Narration language: {brief.language_label} ({brief.language})
Tone: {brief.tone}
Audience: {brief.audience}
Number of chapters: {brief.scenes}{_reference_block(brief)}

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

def generate_story(brief: Brief, check: Callable[[], None] | None = None) -> Story:
    guard = check or (lambda: None)
    guard()
    bible = _extract_json(_chat([
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": _outline_prompt(brief)},
    ], temperature=0.85, max_tokens=6000))

    chapters = _chapters_from(bible)
    log.info("script: outline returned %s of %s chapters", len(chapters), brief.scenes)
    guard()
    chapters = _complete_outline(brief, bible, chapters)[: brief.scenes]
    if len(chapters) < brief.scenes:
        filled = _local_outline(brief)
        log.warning("script: model gave %s of %s chapters, filling the rest locally",
                    len(chapters), brief.scenes)
        chapters = chapters + filled[len(chapters):]

    scenes: list[dict[str, Any]] = []
    previous_tail = ""
    batch_size = 2 if brief.words_per_scene >= 120 else BATCH
    for start in range(0, len(chapters), batch_size):
        guard()
        batch = chapters[start:start + batch_size]
        written = _write_batch(brief, bible, batch, previous_tail)
        log.info("script: batch %s-%s -> %s scenes, words %s", start + 1, start + len(batch),
                 len(written), [len(w["narration"].split()) for w in written])
        scenes.extend(written)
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

    guard()
    _top_up(scenes, chapters, bible, brief, check=guard)

    title = (bible.get("title") or brief.premise[:60]).strip()
    return Story(
        title=title,
        logline=(bible.get("logline") or "").strip(),
        visual_style=(bible.get("visual_style") or brief.style_prompt).strip(),
        characters=(bible.get("characters") or "").strip(),
        scenes=scenes,
        hashtags=_hashtags(bible, brief, title), 
        tags=[t for t in bible.get("tags", []) if isinstance(t, str)][:12],
        language=brief.language,
    )


def _hashtags(bible: dict[str, Any], brief: Brief, title: str) -> list[str]:
    """The outline sometimes drops the tag block when it runs long; rebuild it locally."""
    tags = [h for h in bible.get("hashtags", []) if isinstance(h, str) and h.startswith("#")]
    if len(tags) >= 4:
        return tags[:10]
    base = ["#CeritaFiksi", "#DramaKeluarga", "#KisahInspiratif", "#CeritaPenuh", "#KisahHaru"] \
        if brief.language == "id" else \
        ["#StoryRecap", "#FamilyDrama", "#InspiringStory", "#FullStory", "#EmotionalStory"]
    words = re.findall(r"[A-Za-zÀ-ÿ]{4,}", title)[:3]
    tags = tags + base + [f"#{w[:1].upper()}{w[1:]}" for w in words]
    return list(dict.fromkeys(tags))[:10]


_LOCAL_BEATS = {
    "id": ["Kehidupan yang tenang pecah ketika kabar buruk datang dari kota.",
           "Di tengah tekanan, seseorang menawarkan bantuan yang terasa terlalu murah hati.",
           "Rahasia lama terbuka dan semua orang harus mempertanggungjawabkannya.",
           "Pilihan terakhir diambil, walau harganya jauh lebih mahal dari dugaan."],
    "en": ["The quiet life breaks when bad news arrives from the city.",
           "Under pressure, someone offers help that feels too generous.",
           "An old secret surfaces and everyone must answer for it.",
           "The final choice is made, and it costs far more than expected."],
}


def _chapters_from(bible: dict[str, Any]) -> list[dict[str, Any]]:
    """Small models drift between "chapters", "scenes" and "beats"; accept them all."""
    for key in ("chapters", "scenes", "beats", "plot"):
        raw = bible.get(key)
        if not isinstance(raw, list):
            continue
        chapters = [item for item in raw if isinstance(item, dict)]
        for item in chapters:
            item.setdefault("summary", str(item.get("narration") or item.get("heading") or "")[:200])
        chapters = [item for item in chapters if item.get("summary")]
        if chapters:
            return chapters
    return []


def _local_outline(brief: Brief) -> list[dict[str, Any]]:
    """A beat skeleton so a weak model still produces a video instead of an error."""
    beats = _LOCAL_BEATS["id" if brief.language == "id" else "en"]
    label = "Babak" if brief.language == "id" else "Chapter"
    return [
        {"heading": f"{label} {i + 1}", "summary": beats[i % len(beats)],
         "image_prompt": f"{brief.style_prompt}, cinematic frame, no text"}
        for i in range(brief.scenes)
    ]


def _complete_outline(brief: Brief, bible: dict[str, Any],
                      chapters: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ask for the missing chapters when the model stops short of the requested count."""
    for round_no in range(4):
        if len(chapters) >= brief.scenes:
            break
        need = brief.scenes - len(chapters)
        listed = "\n".join(f'{i + 1}. {c.get("heading", "")} — {c.get("summary", "")}'
                           for i, c in enumerate(chapters))
        prompt = f"""Continue the chapter outline of this {brief.genre} story.

Title: {bible.get('title', '')}
Logline: {bible.get('logline', '')}
Chapters written so far:
{listed}

Write the next {need} chapters, continuing the plot towards its climax and resolution.
Return ONLY JSON: {{"chapters":[{{"heading":"short chapter title","summary":"1-2 sentences","image_prompt":"English cinematic frame, no text"}}]}}"""
        try:
            data = _extract_json(_chat([
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": prompt},
            ], temperature=0.9, max_tokens=6000))
        except ScriptError as exc:
            log.warning("script: outline completion round %s failed: %s", round_no + 1, exc)
            continue
        extra = [c for c in data.get("chapters", []) if isinstance(c, dict) and c.get("summary")]
        log.info("script: outline completion round %s asked %s, got %s", round_no + 1, need, len(extra))
        if not extra:
            break
        chapters.extend(extra[:need])
    return chapters


def _top_up(scenes: list[dict[str, Any]], chapters: list[dict[str, Any]],
            bible: dict[str, Any], brief: Brief, check: Callable[[], None] | None = None) -> None:
    """Rewrite chapters the model wrote too short, so the runtime matches the request."""
    guard = check or (lambda: None)
    target = brief.words_per_scene
    for index, scene in enumerate(scenes):
        if _words(scene["narration"]) >= target * 0.75:
            continue
        guard()
        chapter = chapters[index] if index < len(chapters) else {}
        previous = scenes[index - 1]["narration"][-400:] if index else ""
        prompt = f"""Write the narration for one chapter of this {brief.genre} story.

Title: {bible.get('title', '')}
Logline: {bible.get('logline', '')}
Characters: {bible.get('characters', '')}
Chapter: {scene.get('heading') or chapter.get('heading', '')}
What happens: {chapter.get('summary', scene['narration'])}
Previous narration (do not repeat it): {previous or '(this is the opening)'}

Write about {target} words of spoken narration in {brief.language_label} ({brief.language}).
Present tense, short sentences, sensory detail, one small cliffhanger at the end.
No headings, no stage directions, no lists, no markdown.

Return ONLY JSON: {{"narration":"at least {int(target * 0.85)} words"}}"""
        for _ in range(2):
            try:
                data = _extract_json(_chat([
                    {"role": "system", "content": SYSTEM},
                    {"role": "user", "content": prompt},
                ], temperature=0.9, max_tokens=6000))
            except ScriptError as exc:
                log.warning("script: top-up failed for scene %s: %s", index + 1, exc)
                time.sleep(10)
                continue
            fresh = re.sub(r"\s+", " ", (data.get("narration") or "")).strip()
            log.info("script: top-up scene %s %s -> %s words", index + 1,
                     _words(scene["narration"]), _words(fresh))
            if _words(fresh) > _words(scene["narration"]):
                scene["narration"] = fresh
            if _words(scene["narration"]) >= target * 0.75:
                break


def _write_batch(brief: Brief, bible: dict[str, Any], batch: list[dict[str, Any]],
                 previous_tail: str) -> list[dict[str, Any]]:
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": _scenes_prompt(brief, bible, batch, previous_tail)},
    ]
    try:
        data = _extract_json(_chat(messages, temperature=0.9,
                                   max_tokens=min(16000, max(6000, 500 + len(batch) * brief.words_per_scene * 6))))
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


def _clip_words(text: str, limit: int) -> str:
    """Cut at a word boundary so the title card never ends mid-word."""
    text = text.strip()
    if len(text) <= limit:
        return text
    head = text[:limit]
    cut = head.rsplit(" ", 1)[0] if " " in head else head
    return f"{cut.rstrip(' ,;:—-')}…"


_HEADING_PREFIX = re.compile(
    r"^(?:babak|bagian|chapter|episode|part|ep)\s*\d+\s*[·:.\-–—]?\s*", re.IGNORECASE
)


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
        # The placeholder already suggests "Babak 1 · Judul", so drop that prefix
        # instead of rendering "Chapter 1 · Babak 1 · Judul" on the card.
        label = _HEADING_PREFIX.sub("", heading.lstrip("# ").strip()).strip()
        scenes.append({
            "heading": f"Chapter {i} · {label or 'Story'}",
            "narration": body,
            "image_prompt": f"cinematic scene: {body[:280]}",
        })
    title = scenes[0]["heading"].split("·", 1)[-1].strip() or "Untitled Story"
    return Story(
        title=title[:70],
        logline=_clip_words(scenes[0]["narration"], 180),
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
    tags = " ".join(story.hashtags) if story.hashtags else "#StoryRecap #FamilyDrama"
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
