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

`image_mode: "procedural"` renders in seconds; `"ai"` calls Pollinations
(`image.pollinations.ai`, one image per 45 s on the anonymous tier) and falls back
to the procedural painter whenever the call fails.

No API key is needed anywhere: scripts and images both come from Pollinations (see
the LLM routing section). `POLLINATIONS_TEXT_URL` and `POLLINATIONS_IMAGE_URL` let
tests point at a stub server.

## This container (no root)

The LLM toolchain lives in `/workspace/tools`; system packages come from `apt-get`:

- No local model is required any more: the app calls Pollinations over HTTPS, so
  `tools/ollama` and `tools/models` are dead weight unless you keep them for other
  work.
- `ffmpeg` + `ffprobe` from `apt-get install -y ffmpeg` (they land in `/usr/bin` and
  are found on `PATH`). A missing binary fails every job at the preflight check.

## Layout

- `app/config.py` — voices, styles, aspect presets, env-driven `Settings`.
- `app/llm.py` — Pollinations chat transport, story outline + batched narration,
  JSON salvage, manual-script parsing, description builder.
- `app/images.py` — Pollinations image fetch with rate gate, procedural fallback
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
  `POLLINATIONS_MODELS`; `_top_up` extends short chapters. Without that,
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

## Naskah & gambar: Pollinations

Everything is free and keyless: `app/llm.py` and `app/images.py` talk to
Pollinations' anonymous tier. There is no API key anywhere and no local model to
install. `LLM_PROVIDER` accepts `pollinations` (default) or `offline`; retired
values (`gemini`, `groq`, `freellm`, `ollama`, `openai`) degrade to `pollinations`
with a warning. `IMAGE_PROVIDER` accepts `pollinations` (default) or `procedural`.

Text goes to `POST {POLLINATIONS_TEXT_URL}` (default
`https://text.pollinations.ai/openai`) with an OpenAI chat body; the reply is
`choices[0].message.content`. `POLLINATIONS_MODEL` defaults to `openai-fast`
(aliases: `openai`, `gpt-oss`, `gpt-oss-20b`, `ovh-reasoning`), and
`POLLINATIONS_MODELS` lists extra ids tried after it. `pollinations_status()`
probes `GET {POLLINATIONS_MODELS_URL}` (cached 30 s, 4 s timeout); `/api/options`
exposes it as `llm_state`/`llm_ready`.

The free tier allows one text reply and one image per 45 seconds per IP. A 402
carries "Retry after Ns" in the body (not a header), so `_sleep_for()` parses it
and `_retry_delay()` does the same for images; both wait instead of failing.
`IMAGE_MIN_INTERVAL` defaults to 45 to stay inside the limit. Images come from
`GET {POLLINATIONS_IMAGE_URL}/{urlencoded prompt}` with `width`, `height`,
`nologo=true`, `seed`, and `referrer`; the seed is a SHA-1 prefix reduced modulo
2^31-1 because larger seeds get a 400. Any refusal falls through to procedural art,
so a render never aborts.

A 401/403 or a quota body is permanent and moves to the next provider/model
immediately; 429/5xx are retried with backoff. `active_provider()` reports who
actually answered, and the topbar badge shows that value.

`app/config.py` calls `load_dotenv(ROOT/".env", override=True)`: the repo `.env`
wins over exported shell variables, because a stale `LLM_PROVIDER` in the
environment used to silently switch the app back to a paid model.

## Web Edition (GitHub Pages)

https://antonocik.github.io/storyreel-studio/ serves `docs/index.html`, a single
self-contained file that runs the whole pipeline in the browser: story text from
Pollinations (`POST https://text.pollinations.ai/openai`, OpenAI-compatible, no
key, default model `openai-fast`), AI backgrounds per scene from
`https://image.pollinations.ai/prompt/{prompt}`, a 3.2 s title segment, chapter
cards, karaoke subtitles, Web Speech narration synced through `onboundary`, a
**Suara narasi** picker (`#narrator`: auto/female/male/other) that infers voice
gender from well-known names via `voiceKind()` and nudges pitch, a
WebAudio pad (gated by the **Musik latar** select, so `startMusic()` returns
`null` and the recording gets no audio track when it is set to
"Hilangkan suara latar"), and a MediaRecorder export behind the **Unduh video**
button next to **Putar** (music + subtitles only, since browser TTS audio cannot
be captured).
`pickVideoMime()` asks for MP4 (H.264/AAC) first, so Chrome 111+, Edge, and Safari
save `.mp4`; Firefox and older builds fall through to VP9/VP8 WebM and
`videoExt()` names the file after whatever mime was actually recorded.

`mediaSource()` resolves "Ikuti penulis naskah" (the default) to `pollinations`,
so the writer and the backgrounds always come from the same free provider. The
free tier allows one text reply and one image per 45 seconds per IP:
`pollinationsImage()` retries 402/429/503 with the same body-parsed wait (three
attempts, 70 s cap), and any scene that still fails keeps procedural canvas art
instead of aborting the run. `play()` never waits for artwork: it starts on
procedural frames and swaps images in as they land, and a `finally` re-enables
**Putar** after errors or **Berhenti**. `onboundary` drives the karaoke
highlight and `drawSubtitles()` renders the line holding the active word (with the
previous line above it) instead of the scene's last two lines; when the voice
outruns the word-count estimate the scene stretches instead of cutting the
sentence, and a stalled boundary stream hands the highlight back to the timer. Image seeds must be <= 2147483647, so the story seed
(`hash(premise + chapter count)`) is reduced modulo 2^31-1. Without a reachable
API the page offers the local sample story.

Pages config: source `main` → `/docs`, legacy build, `docs/.nojekyll` present.
Changing the source path needs `POST /repos/{owner}/{repo}/pages/builds` to make
the new path take effect, otherwise the previous deployment keeps being served.

The Python app stays the only place with `edge-tts` audio and `ffmpeg` MP4 output;
the Pages build links to the README for that.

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
