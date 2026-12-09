"""HTTP surface: options, validation, and the artifact bundle."""
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app import main
from app.pipeline import Job


@pytest.fixture()
def client():
    return TestClient(main.app)


def test_health_lists_providers(client):
    body = client.get("/api/health").json()
    assert body["ok"] is True
    assert {"llm", "image", "tts"} <= set(body["providers"])


def test_options_cover_voices_styles_and_aspects(client):
    body = client.get("/api/options").json()
    assert body["voices"] and body["styles"] and body["aspects"]
    assert any(lang["code"] == "id" for lang in body["languages"])


def test_index_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "StoryReel" in response.text


def test_render_without_input_is_rejected(client):
    response = client.post("/api/jobs", json={})
    assert response.status_code == 400
    assert "premis" in response.json()["error"]


def test_unknown_aspect_is_rejected(client):
    response = client.post("/api/jobs", json={"premise": "x", "aspect": "7:3"})
    assert response.status_code == 400


def test_missing_job_returns_404(client):
    assert client.get("/api/jobs/doesnotexist").status_code == 404
    assert client.get("/api/jobs/doesnotexist/bundle").status_code == 404
    assert client.post("/api/jobs/doesnotexist/rerun").status_code == 404


def test_rerun_without_stored_settings_is_rejected(client):
    job = Job(id="nostored")
    main.JOBS[job.id] = job
    try:
        response = client.post(f"/api/jobs/{job.id}/rerun")
        assert response.status_code == 400
    finally:
        main.JOBS.pop(job.id, None)


def test_bundle_zips_every_artifact(client):
    job = Job(id="bundlejob")
    job.story = {"title": "Judul Uji"}
    job.dir.mkdir(parents=True, exist_ok=True)
    (job.dir / "video.mp4").write_bytes(b"video")
    (job.dir / "subtitles.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nhalo\n")
    (job.dir / "description.txt").write_text("deskripsi")
    main.JOBS[job.id] = job
    try:
        response = client.get(f"/api/jobs/{job.id}/bundle")
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/zip"
        archive = zipfile.ZipFile(io.BytesIO(response.content))
        names = set(archive.namelist())
        assert names == {"Judul Uji/video.mp4", "Judul Uji/subtitles.srt",
                         "Judul Uji/description.txt"}
    finally:
        main.JOBS.pop(job.id, None)


def test_bundle_without_files_returns_404(client):
    job = Job(id="emptyjob")
    main.JOBS[job.id] = job
    try:
        assert client.get(f"/api/jobs/{job.id}/bundle").status_code == 404
    finally:
        main.JOBS.pop(job.id, None)


def test_files_route_cannot_escape_the_job_dir(client):
    job = Job(id="escapejob")
    job.dir.mkdir(parents=True, exist_ok=True)
    (job.dir / "ok.txt").write_text("fine")
    main.JOBS[job.id] = job
    try:
        assert client.get(f"/files/{job.id}/ok.txt").text == "fine"
        assert client.get(f"/files/{job.id}/../../etc/passwd").status_code == 404
    finally:
        main.JOBS.pop(job.id, None)
