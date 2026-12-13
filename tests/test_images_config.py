"""Procedural artwork and the config presets the UI reads."""
import asyncio

from PIL import Image

from app import images
from app.config import ASPECTS, LANGUAGES, STYLES, VOICES, settings


def test_procedural_art_matches_requested_size():
    art = images.procedural_art("a lonely boat at dusk", (1280, 720))
    assert art.size == (1280, 720)
    assert art.mode == "RGB"


def test_procedural_art_is_deterministic_per_prompt_and_index():
    first = images.procedural_art("same prompt", (320, 180), index=2).tobytes()
    second = images.procedural_art("same prompt", (320, 180), index=2).tobytes()
    other = images.procedural_art("same prompt", (320, 180), index=3).tobytes()
    assert first == second
    assert first != other


def test_procedural_art_uses_the_supplied_palette():
    art = images.procedural_art("prompt", (64, 64), palette=[(0, 0, 0), (10, 10, 10), (20, 20, 20)])
    reds = [pixel[0] for pixel in art.get_flattened_data()]
    assert sum(reds) / len(reds) < 40


def test_fit_cover_fills_the_frame_without_distortion():
    wide = Image.new("RGB", (400, 100), "red")
    out = images.fit_cover(wide, (200, 200))
    assert out.size == (200, 200)


def test_retry_delay_reads_the_free_limit_message():
    body = '{"error": {"message": "Free limit reached: 1 image every 45 seconds. Retry after 37s."}}'
    assert images._retry_delay(body, 0) == 39


def test_unknown_image_provider_falls_back_to_pollinations(monkeypatch):
    monkeypatch.setattr(settings, "image_provider", "openai")
    assert images.provider_name() == "pollinations"


def test_auto_image_mode_means_pollinations(monkeypatch):
    monkeypatch.setattr(settings, "image_provider", "auto")
    assert images.provider_name() == "pollinations"
    monkeypatch.setattr(settings, "image_provider", "ai")
    assert images.provider_name() == "pollinations"


def test_procedural_image_mode_is_kept(monkeypatch):
    monkeypatch.setattr(settings, "image_provider", "procedural")
    assert images.provider_name() == "procedural"
    assert images.model_name() == ""


def test_pollinations_image_uses_the_prompt_endpoint(monkeypatch):
    captured = {}

    class FakeResponse:
        status_code = 200
        content = b"jpeg-bytes"
        text = ""

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url, params=None):
            captured["url"] = url
            captured["params"] = params
            return FakeResponse()

    monkeypatch.setattr(images.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(images._gate, "wait", lambda: None)
    monkeypatch.setattr(settings, "pollinations_image_model", "")
    raw = asyncio.run(images._pollinations_image("a boat at dusk", 640, 360, index=3))
    assert raw == b"jpeg-bytes"
    assert captured["url"].startswith("https://image.pollinations.ai/prompt/a%20boat%20at%20dusk")
    assert captured["params"]["width"] == "640"
    assert captured["params"]["height"] == "360"
    assert captured["params"]["nologo"] == "true"
    assert captured["params"]["referrer"] == settings.pollinations_referrer
    assert 0 < int(captured["params"]["seed"]) <= 2147483647
    assert "model" not in captured["params"]


def test_config_presets_are_complete():
    assert all({"id", "label", "lang"} <= set(voice) for voice in VOICES)
    assert all({"code", "label", "voice"} <= set(lang) for lang in LANGUAGES)
    assert all({"id", "label"} <= set(style) for style in STYLES)
    assert {"16:9", "9:16", "1:1"} <= set(ASPECTS)


def test_every_language_voice_is_listed():
    ids = {voice["id"] for voice in VOICES}
    assert all(lang["voice"] in ids for lang in LANGUAGES)


def test_aspect_presets_expose_positive_dimensions():
    assert all(preset["w"] > 0 and preset["h"] > 0 for preset in ASPECTS.values())
