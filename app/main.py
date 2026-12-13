"""FastAPI application: story script API + video render jobs + static UI."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from pydantic import BaseModel, Field

from . import images, llm, reference
from .config import ASPECTS, JOBS_DIR, LANGUAGES, STYLES, VOICES, settings
from .pipeline import Job, JobCancelled, run_job

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"

app = FastAPI(title="StoryReel Studio", version="1.0.0")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

JOBS: dict[str, Job] = {}
_LOCK = threading.Lock()
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="render")
_JOB_FILE = "job.json"


def _persist(job: Job) -> None:
    try:
        job.dir.mkdir(parents=True, exist_ok=True)
        (job.dir / _JOB_FILE).write_text(json.dumps(job.to_dict(), ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _restore() -> None:
    for path in JOBS_DIR.glob(f"*/{_JOB_FILE}"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            job = Job(id=data["id"])
            job.__dict__.update({k: v for k, v in data.items() if k in job.__dict__})
            if job.status == "running":
                job.status, job.stage, job.message = "error", "error", "Server restart: render dihentikan."
            JOBS[job.id] = job
        except Exception:  # noqa: BLE001 - a corrupt job file must not break startup
            continue


_restore()


# --------------------------------------------------------------------- schemas

class Scene(BaseModel):
    heading: str = ""
    narration: str = ""
    image_prompt: str = ""


class StoryPayload(BaseModel):
    title: str
    logline: str = ""
    visual_style: str = ""
    characters: str = ""
    scenes: list[Scene]
    hashtags: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    language: str = "id"


class ReferenceRequest(BaseModel):
    url: str
    with_captions: bool = False
    lang: str = "en"


class ScriptRequest(BaseModel):
    premise: str
    language: str = "id"
    genre: str = "period family drama"
    tone: str = "heartwarming, emotional, inspiring"
    scenes: int = Field(8, ge=2, le=80)
    words_per_scene: int = Field(150, ge=40, le=400)
    style: str = "period-drama"
    audience: str = "general audience, family friendly"
    outline: list[str] = Field(default_factory=list)


class RenderRequest(BaseModel):
    premise: str = ""
    script_text: str = ""
    story: StoryPayload | None = None
    language: str = "id"
    language_label: str = "Bahasa Indonesia"
    genre: str = "period family drama"
    tone: str = "heartwarming, emotional, inspiring"
    scenes: int = Field(8, ge=2, le=80)
    words_per_scene: int = Field(150, ge=40, le=400)
    style: str = "period-drama"
    aspect: str = "16:9"
    voice: str = "id-ID-ArdiNeural"
    rate: str = "+0%"
    image_mode: str = "ai"
    burn_subtitles: bool = True
    highlight_words: bool = False
    audience: str = "general audience, family friendly"


# --------------------------------------------------------------------- routes

@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/options")
async def options() -> dict[str, Any]:
    # The Pollinations probe is a blocking socket call; keep it off the event loop.
    state = await run_in_threadpool(llm.provider_state)
    return {
        "voices": VOICES,
        "languages": LANGUAGES,
        "styles": [{"id": s["id"], "label": s["label"]} for s in STYLES],
        "aspects": [{"id": k, **v} for k, v in ASPECTS.items()],
        "providers": {
            "llm": llm.provider_name(),
            "llm_active": llm.active_provider() or None,
            "llm_fallback": settings.llm_fallback or None,
            "llm_model": llm.model_name(),
            "llm_state": state,
            "llm_ready": state == "ok",
            "llm_base": llm.provider_base(),
            "image": images.provider_name(),
            "image_model": images.model_name(),
            "tts": "edge-tts",
            "max_scenes": settings.max_scenes,
        },
    }


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "jobs": len(JOBS), "providers": (await options())["providers"]}


@app.post("/api/script")
async def make_script(req: ScriptRequest) -> dict[str, Any]:
    style = next((s for s in STYLES if s["id"] == req.style), STYLES[0])
    language = next((l for l in LANGUAGES if l["code"] == req.language), LANGUAGES[0])
    brief = llm.Brief(
        premise=req.premise.strip(),
        language=req.language,
        language_label=language["label"],
        genre=req.genre,
        tone=req.tone,
        scenes=req.scenes,
        words_per_scene=req.words_per_scene,
        style_prompt=style["prompt"],
        audience=req.audience,
        outline=[beat for beat in req.outline if beat.strip()],
    )
    if not brief.premise:
        raise HTTPException(400, "Premis cerita tidak boleh kosong.")
    try:
        story = await run_in_threadpool(llm.generate_story, brief)
    except llm.ScriptError as exc:
        raise HTTPException(502, str(exc)) from exc
    data = story.to_dict()
    data["estimated_minutes"] = round(
        sum(len(s["narration"].split()) for s in story.scenes) / llm.WORDS_PER_MINUTE, 1
    )
    return data


@app.post("/api/reference")
async def analyze_reference(req: ReferenceRequest) -> dict[str, Any]:
    try:
        return await run_in_threadpool(
            reference.analyze, req.url, with_captions=req.with_captions, lang=req.lang
        )
    except reference.ReferenceError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/jobs")
async def create_job(req: RenderRequest) -> dict[str, Any]:
    if not req.story and not req.script_text.strip() and not req.premise.strip():
        raise HTTPException(400, "Isi premis cerita atau tempel naskah dulu.")
    if req.aspect not in ASPECTS:
        raise HTTPException(400, "Rasio video tidak dikenal.")

    payload = req.model_dump()
    if payload.get("story"):
        payload["story"]["language"] = req.language
    return _start_job(payload, mode="story" if req.story else
                      ("manual" if req.script_text.strip() else "auto"))


def _start_job(payload: dict[str, Any], *, mode: str = "auto") -> dict[str, Any]:
    job = Job(id=uuid.uuid4().hex[:12])
    job.config = {
        "aspect": payload.get("aspect", "16:9"), "style": payload.get("style", "period-drama"),
        "voice": payload.get("voice", "id-ID-ArdiNeural"),
        "scenes": payload.get("scenes", 8), "image_mode": payload.get("image_mode", "ai"),
        "mode": mode, "request": payload,
    }
    with _LOCK:
        JOBS[job.id] = job
    _persist(job)

    def progress(stage: str, pct: float, message: str) -> None:
        job.stage = stage
        job.progress = max(job.progress, min(100.0, pct))
        job.message = message
        job.updated = time.time()
        if stage in {"script", "art", "voice", "done"} or int(pct) % 10 == 0:
            _persist(job)

    def worker() -> None:
        job.status, job.stage = "running", "script"
        job.message = "Memulai produksi…"
        job.updated = time.time()
        _persist(job)
        try:
            asyncio.run(run_job(job, payload, progress))
            job.status, job.stage = "done", "done"
            job.progress = 100.0
        except JobCancelled:
            job.status, job.stage = "cancelled", "cancelled"
            job.message = "Produksi dibatalkan."
        except Exception as exc:  # noqa: BLE001 - reported through the job status
            job.status, job.stage = "error", "error"
            job.error = f"{type(exc).__name__}: {exc}"
            job.message = "Produksi gagal."
        finally:
            job.updated = time.time()
            if job.delete_after:
                with _LOCK:
                    JOBS.pop(job.id, None)
                shutil.rmtree(job.dir, ignore_errors=True)
            else:
                _persist(job)

    _POOL.submit(worker)
    return {"job_id": job.id}


@app.get("/api/jobs")
async def list_jobs() -> list[dict[str, Any]]:
    jobs = sorted(JOBS.values(), key=lambda j: j.created, reverse=True)[:40]
    return [
        {"id": j.id, "status": j.status, "stage": j.stage, "progress": round(j.progress, 1),
         "message": j.message, "title": (j.story or {}).get("title", ""),
         "stats": j.stats, "created": j.created}
        for j in jobs
    ]


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str) -> dict[str, Any]:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Job tidak ditemukan.")
    return job.to_dict()


@app.delete("/api/jobs/{job_id}")
async def delete_job(job_id: str) -> dict[str, str]:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Job tidak ditemukan.")
    if job.status in {"running", "queued"}:
        job.cancel = True
        job.delete_after = True
        job.message = "Menghentikan produksi…"
        return {"cancelling": job_id}
    with _LOCK:
        JOBS.pop(job_id, None)
    shutil.rmtree(job.dir, ignore_errors=True)
    return {"deleted": job_id}


@app.get("/files/{job_id}/{filename:path}")
async def files(job_id: str, filename: str) -> FileResponse:
    job = JOBS.get(job_id)
    base = (job.dir if job else JOBS_DIR / job_id).resolve()
    target = (base / filename).resolve()
    if not str(target).startswith(str(base)) or not target.is_file():
        raise HTTPException(404, "File tidak ditemukan.")
    return FileResponse(target)


@app.get("/api/jobs/{job_id}/bundle")
async def bundle(job_id: str) -> FileResponse:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Job tidak ditemukan.")
    wanted = ("video.mp4", "subtitles.srt", "subtitles.ass", "thumbnail.jpg",
              "description.txt", "metadata.json", "audio/music.mp3")
    present = [name for name in wanted if (job.dir / name).is_file()]
    if not present:
        raise HTTPException(404, "Belum ada berkas untuk diunduh.")
    title = _safe_title(job)
    handle, tmp = tempfile.mkstemp(prefix=f"storyreel-{job_id}-", suffix=".zip")
    os.close(handle)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as archive:
        for name in present:
            archive.write(job.dir / name, arcname=f"{title}/{Path(name).name}")
    return FileResponse(
        tmp, media_type="application/zip", filename=f"{title}.zip",
        background=BackgroundTask(lambda: os.unlink(tmp)),
    )


@app.post("/api/jobs/{job_id}/rerun")
async def rerun_job(job_id: str) -> dict[str, Any]:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Job tidak ditemukan.")
    payload = (job.config or {}).get("request")
    if not payload and job.story:
        payload = {"story": job.story,
                   **{key: job.config.get(key) for key in
                      ("language", "style", "aspect", "voice", "image_mode", "scenes")}}
    if not payload:
        raise HTTPException(400, "Render ini tidak menyimpan setelan untuk diulang.")
    return _start_job(payload, mode="rerun")


def _safe_title(job: Job) -> str:
    raw = (job.story or {}).get("title", "") or job.id
    cleaned = "".join(c for c in raw if c.isalnum() or c in " -_").strip()
    return cleaned[:70] or job.id


@app.get("/api/jobs/{job_id}/download")
async def download(job_id: str) -> FileResponse:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Job tidak ditemukan.")
    video = job.dir / "video.mp4"
    if not video.is_file():
        raise HTTPException(404, "Video belum tersedia.")
    return FileResponse(video, media_type="video/mp4", filename=f"{_safe_title(job)}.mp4")


@app.exception_handler(HTTPException)
async def http_error(_: Any, exc: HTTPException) -> JSONResponse:
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
