# AGENTS.md

Repository notes for future sessions.

## What this is

StoryReel Studio — a FastAPI + vanilla-JS web app that turns a story premise into a
long-form narrated video (script → AI/procedural art → edge-tts narration → ffmpeg
render with burned subtitles, ambient score, chapters, thumbnail, YouTube metadata).

## Run / test

The runtime image is rebuilt between sessions: `pip install -r requirements.txt` and
`apt-get install ffmpeg` may be needed again before `./run.sh` works. `run.sh` tries
apt first and falls back to the `static-ffmpeg` wheel (ffmpeg + ffprobe) when apt is
unavailable, so a reset container usually heals itself.

```bash
pip install -r requirements.txt          # ffmpeg must be on PATH
./run.sh                                 # serves http://0.0.0.0:12000
```

Tests (pytest, real code paths, no mocks):

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q                 # fast: JSON salvage, subtitles, API, art
RUN_E2E=1 .venv/bin/python -m pytest -q       # adds a 30 s real render with edge-tts
```

Smoke test without the UI:

```bash
curl -s localhost:12000/api/health
curl -s -X POST localhost:12000/api/jobs -H 'Content-Type: application/json' \
  -d '{"premise":"...","language":"id","scenes":2,"words_per_scene":60,
       "image_mode":"procedural","aspect":"16:9","voice":"id-ID-ArdiNeural"}'
curl -s localhost:12000/api/jobs/<id>
```

`image_mode: "procedural"` renders in seconds; `"ai"` calls Gemini
(`gemini-2.5-flash-image`, ~10 s per image) and falls back to the procedural
painter whenever the call fails.

Set `GEMINI_API_KEY` to use Gemini for both script and images. Without any key the
app still runs: scripts go to a local Ollama (see the LLM routing section) and every
frame is procedural art. `GEMINI_BASE_URL` lets tests point at a stub server.

## This container (no root)

The LLM toolchain lives in `/workspace/tools`; system packages come from `apt-get`:

- `tools/ollama/bin/ollama` with `OLLAMA_MODELS=/workspace/tools/models` (qwen2.5:14b
  default, qwen2.5:7b faster). Start it as `OLLAMA_ORIGINS='*' OLLAMA_KEEP_ALIVE=10m
  ollama serve`; the origin wildcard is what lets the GitHub-Pages edition talk to it
  from the browser. Load only one model at a time: 14b + 9b + 7b together exceed the
  15 GB RAM and the container restarts.
- `ffmpeg` + `ffprobe` from `apt-get install -y ffmpeg` (they land in `/usr/bin` and
  are found on `PATH`). A missing binary fails every job at the preflight check.

## Layout

- `app/config.py` — voices, styles, aspect presets, env-driven `Settings`.
- `app/llm.py` — Ollama/Gemini/Groq chat transport, story outline +
  batched narration, JSON salvage, manual-script parsing, description builder.
- `app/images.py` — Gemini image fetch with rate gate, procedural fallback
  painter, cover-crop helper.
- `app/tts.py` — edge-tts synthesis with word boundaries and punctuation restore.
- `app/subtitles.py` — cue grouping, ASS (burn-in) and SRT writers.
- `app/audio.py` — procedural ambient score, wav helpers, concat.
- `app/render.py` — Ken Burns stills, concat, single-pass subtitle burn + audio mix
  (sidechain ducking, loudnorm).
- `app/pipeline.py` — the job pipeline and progress events.
- `app/main.py` — FastAPI routes, in-memory job store, file serving, `.zip` bundle
  and re-run endpoints.
- `static/` — UI (no build step, no CDN dependency).

## Conventions

- Everything user-facing in the UI is Indonesian; code/comments in English.
- Jobs are in-memory (`JOBS` dict) and mirrored to `data/jobs/<id>/job.json`.
- Long-running work runs in a `ThreadPoolExecutor` worker via `asyncio.run`.
- ffmpeg filtergraphs are built as single-pass strings; keep the `cwd=workdir`
  trick when referencing `subtitles.ass`.
- Free-tier limits are the main constraint: one image per 45 s, LLM calls take
  10–40 s each. Narration is requested in batches (2 chapters when
  `words_per_scene >= 120`, else 3) because a single giant JSON reply gets
  truncated.
- Free endpoints answer `402`/`429` with the wait spelled out in the body and
  `503` when a model is busy. `llm._chat` retries those (honouring "Retry after
  Ns") and hands a drained model to the next one in `_models()`. Do not treat 402
  as fatal: that silently shortened every chapter.

## Gotchas

- edge-tts must be created with `boundary="WordBoundary"`, otherwise only
  sentence boundaries arrive and subtitles collapse into one long cue.
- `render_still` must NOT use `-loop 1` together with `zoompan d=N` (frames get
  multiplied); pass a single image and let zoompan expand it.
- `Image.open` before passing art to the PIL card builders; those expect images,
  not paths.
- Free models regularly answer 503/502/429 and `402` with the wait in the body.
  `_chat` retries those, honours "Retry after Ns", then tries the next model in
  `GEMINI_TEXT_FALLBACKS`; `_top_up` extends short chapters. Without that,
  chapters silently end up at 40 words instead of 150.
- The model's JSON is unreliable: it truncates mid-string, appends one bracket too
  many, or embeds stray quotes. `_extract_json` repairs all three (`_close_json`,
  `_balance`, `raw_decode`); never tighten it back to a bare `json.loads`.
- The outline sometimes returns fewer chapters than requested and drops the
  hashtag block; `_complete_outline` (4 rounds) and `_hashtags` repair both.
- edge-tts streams can stall forever on a bad connection; the stream is wrapped
  in `asyncio.wait_for(..., 90)`.
- Cancellation is cooperative: `_pause(job)` runs between scenes and `llm.generate_story`
  takes a `check` callback, so a stop request lands within one LLM/TTS call.
- When `burn_subtitles` is off, the ASS title card is not rendered, so
  `make_title_card` paints the title onto the plate instead.

Cues carry their `words` list so `build_ass(highlight=True)` can emit one dialogue
per word (karaoke). Only the first shot of a cue fades; later shots must not, or the
whole block blinks on every word. Karaoke is off unless the request sets
`highlight_words`.

## Frontend design system

`static/style.css` is a small token-based design system: dark neutral surfaces
(`--surface`, `--line`), one amber accent (`--accent`, `--accent-bright`,
`--accent-ink`) and a radius scale (`--r-xs` … `--r-lg`). Add new UI by reusing
those tokens; do not hardcode hex values.

The same token values and component shapes are mirrored in `docs/index.html`
(Web Edition), so a change to one UI should be mirrored in the other. Both use the
system font stack — no webfont request — and the `--line-2` name is kept as an
alias of `--line-strong` for older rules.

Conventions worth keeping:
- Panels use `<h2 class="panel-title"><i>1</i>Label</h2>`; the `<i>` is the
  numbered chip drawn by CSS.
- Range inputs read `--fill` (set from `bindSliders`) to paint the filled track.
- Checkboxes are custom-painted from `input[type=checkbox]` inside `.check`.
- `showProgress()` hides the empty state; `showResult()` hides the progress card,
  so a finished render never shows a stale 100% bar.
- Bump the `?v=` query on `style.css`/`app.js` in `index.html` after editing them,
  otherwise the browser keeps the cached copy.

## Remote

`origin` → https://github.com/antonocik/storyreel-studio (public, default branch `main`).
Public because GitHub Pages on a free plan needs it.
The GitHub App token available in this environment is read-only, so pushes need a
PAT supplied at run time (`git -c credential.helper=…`); never store it in
`.git/config` or commit it.

## Naskah (LLM) routing

Everything is free: no Pollinations, no paid key, no OpenAI. `openai` is not a
provider any more — a leftover `LLM_PROVIDER=openai` or `IMAGE_PROVIDER=openai`
degrades to the free chain instead of failing. `app/llm.py` resolves
`LLM_PROVIDER=auto` to the first usable free backend — `ollama_available()` probes
`GET {OLLAMA_BASE_URL}/api/tags` (cached 30 s, 1 s timeout), then `GEMINI_API_KEY`,
then `GROQ_API_KEY`, and finally falls back to `ollama` so the error message tells
the user to start it. Default model is `qwen2.5:14b` (best Indonesian prose, ~3.5
tok/s on 4 CPU cores); `qwen2.5:7b` is ~1.7x faster but rougher, and `llama3.2` (3B)
is lighter still. `gemma2:9b` writes nice prose but drifts off-premise, so it is not
the default. A missing model gets a 404 message naming the exact `ollama pull`
command. `provider_chain()` appends `LLM_FALLBACK` when set.

`freellm` is the optional FreeLLMAPI router (github.com/tashfeenahmed/freellmapi):
an OpenAI-compatible `/v1` that fans out to dozens of free
tiers behind one unified key. `FREELLM_BASE_URL` has no default on purpose: an
empty address keeps the provider out of the chain, so the app never contacts a
host the user did not name (the Web Edition field starts empty for the same
reason). `freellm_status()` probes
`{FREELLM_BASE_URL}/models` (cached 30 s) *with* the unified key and returns
`ok` (200), `key` (401/403: router up, `FREELLM_API_KEY` missing or rejected) or
`down` (nothing answers). The key has to be sent, because `/v1/models` answers 401
anonymously and an unauthenticated probe cannot tell a working setup from a wrong
key. `/api/options` exposes that state as `llm_state`, and the UI turns the Naskah
and Gambar badges red with a hint instead of failing later at script time.
`freellm_available()` is just `status == "ok"`, and a dead port raises at once so
the chain moves on instead of burning five retries.
`FREELLM_MODEL=kilo-auto/free` is the default because it is the routed id that
keeps answering; the `auto:*` aliases can land on guard models that reject a plain
chat request, and `kilo-auto/free` upstream reports itself as
`reflection/beam-contributor` (the router records that drift in `served_model`).
`FREELLM_MODELS` is our own handover, tried only if the router refuses the first
id. Never send `response_format` through the router: it drops the request for any
model that does not support it.

Images ride the same router: `IMAGE_PROVIDER=freellm` posts to
`{FREELLM_BASE_URL}/images/generations` with `response_format: b64_json` and
`size: WxH`, and any refusal falls through to procedural art. `auto` now means
freellm, then Gemini, then procedural — the order is in `images.provider_name()`,
and `tests/test_images_config.py` pins it.

`app/render.py::ensure_tools()` puts a static ffmpeg on `PATH` before any subprocess
runs: this container has no ffmpeg package, so `FFMPEG_DIR` (or a `tools/ffmpeg`
folder) is what makes a render work when uvicorn was started without `run.sh`.

A 401/403
or a quota body is permanent and moves to the next provider immediately; 429/5xx are
retried with backoff. `active_provider()` reports who actually answered, and the
topbar badge shows that value.

Gemini free tiers drain one model at a time, so `_models()` lists the configured
model first and then `GEMINI_TEXT_FALLBACKS` (default
`gemini-3.5-flash-lite,gemini-flash-latest`). A drained or retired model hands over
to the next model before the provider is given up; only 401/403 stop at once,
because a rejected key fails on every model. `gemini-3.5-flash` is paid-tier on a
free key (429 `RESOURCE_EXHAUSTED`), so `.env` here points `GEMINI_TEXT_MODEL` at
`gemini-3.5-flash-lite`. Some models answer `thinkingConfig` with a bare
`400 INVALID_ARGUMENT`, so a Gemini 400 is retried once without it on the same
attempt — not as a separate retry, or the retry budget runs out.

Ollama is spoken to over its OpenAI-compatible `/v1/chat/completions` with no
Authorization header; Gemini keeps its native `generateContent` shape.

`app/config.py` calls `load_dotenv(ROOT/".env", override=True)`: the repo `.env`
wins over exported shell variables, because a stale `LLM_PROVIDER` in the
environment used to silently switch the app back to a paid model.

## Web Edition (GitHub Pages)

https://antonocik.github.io/storyreel-studio/ serves `docs/index.html`, a single
self-contained file that runs the whole pipeline in the browser: story text from
OpenAI Chat Completions (`POST /v1/chat/completions`, `response_format`
`json_object`) using a key the visitor pastes in, procedural
canvas art per scene, a 3.2 s title segment, chapter cards, karaoke subtitles,
Web Speech narration synced through `onboundary`, a WebAudio pad, and a
MediaRecorder `.webm` export (music + subtitles only, since browser TTS audio
cannot be captured).

Story text comes from one of four free backends chosen in the panel:
FreeLLMAPI (OpenAI-compatible, unified key, model `auto`, address typed in by the
visitor — the field starts empty), Gemini (`generateContent` with `responseMimeType: json_object`, key in
`x-goog-api-key`), Groq (OpenAI-compatible), or a local Ollama
(`http://127.0.0.1:11434/v1`, no key — needs `OLLAMA_ORIGINS=*` so the page's origin
is allowed). All four answer CORS preflights, so the request goes straight from the
browser. Keys live in `localStorage` only with the "ingat" checkbox.

`mediaSource()` keeps the two panels in step: "Ikuti penulis naskah" (the default)
resolves to the writer's provider, so FreeLLMAPI writes the script and FreeLLMAPI
(`POST /v1/images/generations`, `response_format: b64_json`) draws the backgrounds,
Gemini does both through `gemini-2.5-flash-image`, and Groq/Ollama fall back to
procedural canvas art. A failed scene keeps procedural art instead of aborting the
run. Without a usable key the page offers the local sample story.

The router only accepts the page's origin when it is listed in `DASHBOARD_ORIGINS`,
and Chrome asks for local-network access before a public page may reach
`127.0.0.1`; the panel's help `<details>` spells both out. The Python app has
neither problem because the server calls the router.

Pages config: source `main` → `/docs`, legacy build, `docs/.nojekyll` present.
Changing the source path needs `POST /repos/{owner}/{repo}/pages/builds` to make
the new path take effect, otherwise the previous deployment keeps being served.

The Python app stays the only place with `edge-tts` audio, AI images and `ffmpeg`
MP4 output; the Pages build links to the README for that.

## Reference analysis (yt-dlp)

`app/reference.py` reads a YouTube video's shape without downloading it:
`yt_dlp.YoutubeDL({... "skip_download": True}).extract_info(url)` returns
`chapters` (title + `start_time`) and `duration`; `summarize()` derives per-chapter
seconds and a `blueprint` (chapters, seconds/chapter, words/chapter at
`DEFAULT_WPM`). `POST /api/reference` exposes it; the UI panel "Referensi YouTube"
calls it and **Pakai struktur ini** sets the scene sliders and sends the chapter
titles as `outline` to `/api/script`, where `_reference_block()` injects them into
the outline prompt.

Notes:
- yt-dlp runs in the server process, so the Pages build cannot offer it.
- Only YouTube hosts are accepted (`normalize_url`); a bare 11-char id works.
- Datacenter IPs sometimes hit YouTube bot checks — the error surfaces as HTTP 422
  with the first line of yt-dlp's message.
- `with_captions` parses the VTT it already asked yt-dlp for; keep it opt-in.
