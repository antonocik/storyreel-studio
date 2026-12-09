"""End-to-end render: real ffmpeg, real edge-tts, procedural art.

Slow (~1 min) and needs the network for edge-tts, so it is opt-in:
`RUN_E2E=1 pytest tests/test_render_e2e.py`.
"""
import os
import time

import pytest
from fastapi.testclient import TestClient

from app import main

pytestmark = pytest.mark.skipif(os.getenv("RUN_E2E") != "1", reason="set RUN_E2E=1 to render a video")


def test_two_scene_render_produces_every_artifact():
    client = TestClient(main.app)
    payload = {
        "story": {
            "title": "Uji Render",
            "logline": "Dua babak pendek untuk menguji pipeline.",
            "visual_style": "cinematic",
            "characters": "",
            "scenes": [
                {"heading": "Chapter 1 · Awal", "narration": "Pagi datang di kampung kecil. "
                 "Seorang gadis membuka pintu dan menyapa tetangganya dengan senyum lebar.",
                 "image_prompt": "girl opening a door at dawn"},
                {"heading": "Chapter 2 · Akhir", "narration": "Malam tiba dan lampu menyala. "
                 "Ia menutup buku lalu berjanji akan kembali esok hari.",
                 "image_prompt": "girl closing a book at night"},
            ],
            "hashtags": ["#Uji"],
        },
        "language": "id",
        "aspect": "16:9",
        "voice": "id-ID-GadisNeural",
        "image_mode": "procedural",
        "scenes": 2,
        "words_per_scene": 40,
    }
    job_id = client.post("/api/jobs", json=payload).json()["job_id"]

    deadline = time.time() + 420
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] in {"done", "error", "cancelled"}:
            break
        time.sleep(3)

    assert job["status"] == "done", job.get("error")
    assert job["stats"]["scenes"] == 2
    assert job["stats"]["duration"] > 20

    for name in ("video.mp4", "subtitles.srt", "subtitles.ass", "thumbnail.jpg",
                 "description.txt", "metadata.json"):
        assert (main.JOBS[job_id].dir / name).is_file(), name

    bundle = client.get(f"/api/jobs/{job_id}/bundle")
    assert bundle.status_code == 200
    client.delete(f"/api/jobs/{job_id}")
