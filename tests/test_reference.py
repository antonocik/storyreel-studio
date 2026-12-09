"""Reference analysis: URL handling, chapter pacing, and the HTTP endpoint."""
import pytest
from fastapi.testclient import TestClient

from app import main, reference

INFO = {
    "id": "L-uIvle6HzE",
    "title": "The Miracle Girl",
    "channel": "Bình Luận Phim",
    "duration": 8042,
    "view_count": 2474616,
    "upload_date": "20261126",
    "webpage_url": "https://www.youtube.com/watch?v=L-uIvle6HzE",
    "chapters": [
        {"start_time": 0.0, "title": "Arrival"},
        {"start_time": 671.0, "title": "The herb"},
        {"start_time": 1342.0, "title": "The spring"},
    ],
}

VTT = """WEBVTT

00:00:00.000 --> 00:00:05.000
The family walked home
through the rain.

00:00:05.000 --> 00:01:00.000
They spoke of the harvest and the coming winter, counting every coin
they had left and hoping the river would stay calm until spring.
"""


def test_normalize_url_accepts_ids_and_youtube_hosts():
    assert reference.normalize_url("L-uIvle6HzE") == "https://www.youtube.com/watch?v=L-uIvle6HzE"
    assert reference.normalize_url("youtu.be/L-uIvle6HzE").startswith("youtu.be/")
    assert reference.normalize_url("https://www.youtube.com/watch?v=L-uIvle6HzE").startswith("https://")


@pytest.mark.parametrize("value", ["", "   ", "https://vimeo.com/12345", "https://example.com/x"])
def test_normalize_url_rejects_other_hosts(value):
    with pytest.raises(reference.ReferenceError):
        reference.normalize_url(value)


def test_summarize_derives_chapter_lengths_and_blueprint():
    result = reference.summarize(INFO)

    assert result["duration_label"] == "2:14:02"
    assert result["upload_date"] == "2026-11-26"
    assert [c["title"] for c in result["chapters"]] == ["Arrival", "The herb", "The spring"]
    assert result["chapters"][0]["seconds"] == 671.0
    assert result["chapters"][2]["seconds"] == 6700.0  # last chapter runs to the end

    blueprint = result["blueprint"]
    assert blueprint["chapters"] == 3
    assert blueprint["words_per_minute"] == reference.DEFAULT_WPM
    assert blueprint["total_words"] == pytest.approx(8042 / 60 * reference.DEFAULT_WPM, rel=0.01)


def test_summarize_without_chapters_treats_the_video_as_one_block():
    result = reference.summarize({"duration": 600, "title": "Short"})
    assert result["chapters"] == []
    assert result["blueprint"]["chapters"] == 1
    assert result["blueprint"]["seconds_per_chapter"] == 600


def test_words_per_minute_reads_the_transcript():
    pace = reference.words_per_minute_from_vtt(VTT)
    assert pace is not None
    assert 10 <= pace <= 120


def test_words_per_minute_needs_enough_speech():
    assert reference.words_per_minute_from_vtt("WEBVTT\n\n00:00:00.000 --> 00:00:10.000\nhi\n") is None


@pytest.fixture()
def client():
    return TestClient(main.app)


def test_reference_endpoint_returns_structure(client, monkeypatch):
    monkeypatch.setattr(reference, "analyze", lambda url, **kw: reference.summarize(INFO))
    body = client.post("/api/reference", json={"url": "L-uIvle6HzE"}).json()
    assert body["title"] == "The Miracle Girl"
    assert body["blueprint"]["chapters"] == 3


def test_reference_endpoint_reports_bad_links(client):
    response = client.post("/api/reference", json={"url": "https://vimeo.com/1"})
    assert response.status_code == 422
    assert "YouTube" in response.json()["error"]
