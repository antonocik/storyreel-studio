"""Procedural artwork and the config presets the UI reads."""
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


def test_aspect_ratio_snaps_to_the_closest_preset():
    assert images._aspect_ratio(1920, 1080) == "16:9"
    assert images._aspect_ratio(1080, 1920) == "9:16"
    assert images._aspect_ratio(1080, 1080) == "1:1"


def test_unknown_image_provider_falls_back_to_a_free_backend(monkeypatch):
    monkeypatch.setattr(settings, "image_provider", "openai")
    monkeypatch.setattr(settings, "freellm_api_key", "")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    assert images.provider_name() == "procedural"
    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    assert images.provider_name() == "gemini"


def test_freellm_router_is_the_default_image_backend(monkeypatch):
    monkeypatch.setattr(settings, "image_provider", "auto")
    monkeypatch.setattr(settings, "freellm_api_key", "router-key")
    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    assert images.provider_name() == "freellm"
    assert images.model_name() == settings.freellm_image_model


def test_ai_image_mode_means_the_router(monkeypatch):
    monkeypatch.setattr(settings, "image_provider", "ai")
    monkeypatch.setattr(settings, "freellm_api_key", "router-key")
    assert images.provider_name() == "freellm"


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
