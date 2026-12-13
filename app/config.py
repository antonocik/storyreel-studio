"""Static configuration: voices, visual styles, aspect ratios, env-driven settings."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent

# The repo .env wins over exported shell variables: a stale LLM_PROVIDER left in the
# environment must not quietly send scripts back to a paid model.
load_dotenv(ROOT / ".env", override=True)
DATA_DIR = Path(os.getenv("STORYREEL_DATA", ROOT / "data"))
JOBS_DIR = DATA_DIR / "jobs"
JOBS_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- voices
# Curated edge-tts voices. Any edge-tts voice id can be passed explicitly.
VOICES = [
    {"id": "id-ID-ArdiNeural", "label": "Ardi · Indonesia (pria)", "lang": "id"},
    {"id": "id-ID-GadisNeural", "label": "Gadis · Indonesia (wanita)", "lang": "id"},
    {"id": "en-US-AndrewNeural", "label": "Andrew · English US (pria)", "lang": "en"},
    {"id": "en-US-AriaNeural", "label": "Aria · English US (wanita)", "lang": "en"},
    {"id": "en-GB-RyanNeural", "label": "Ryan · English UK (pria)", "lang": "en"},
    {"id": "en-GB-SoniaNeural", "label": "Sonia · English UK (wanita)", "lang": "en"},
    {"id": "en-US-AnaNeural", "label": "Ana · English US (anak)", "lang": "en"},
    {"id": "ms-MY-OsmanNeural", "label": "Osman · Melayu (pria)", "lang": "ms"},
    {"id": "fil-PH-AngeloNeural", "label": "Angelo · Filipino (pria)", "lang": "fil"},
    {"id": "hi-IN-MadhurNeural", "label": "Madhur · Hindi (pria)", "lang": "hi"},
    {"id": "zh-CN-YunxiNeural", "label": "Yunxi · Mandarin (pria)", "lang": "zh"},
    {"id": "ja-JP-KeitaNeural", "label": "Keita · Japanese (pria)", "lang": "ja"},
    {"id": "es-ES-AlvaroNeural", "label": "Álvaro · Español (hombre)", "lang": "es"},
]

LANGUAGES = [
    {"code": "id", "label": "Bahasa Indonesia", "voice": "id-ID-ArdiNeural"},
    {"code": "en", "label": "English", "voice": "en-US-AndrewNeural"},
    {"code": "ms", "label": "Bahasa Melayu", "voice": "ms-MY-OsmanNeural"},
    {"code": "fil", "label": "Filipino", "voice": "fil-PH-AngeloNeural"},
    {"code": "hi", "label": "हिन्दी (Hindi)", "voice": "hi-IN-MadhurNeural"},
    {"code": "es", "label": "Español", "voice": "es-ES-AlvaroNeural"},
]

# ---------------------------------------------------------------- visual styles
STYLES = [
    {
        "id": "period-drama",
        "label": "Period Drama (historical, warm)",
        "prompt": "cinematic historical period drama still, warm golden candlelight, "
                  "rich earthy palette, soft film grain, shallow depth of field, "
                  "detailed period costumes and props, 35mm anamorphic look",
        "palette": [(38, 26, 18), (92, 60, 32), (168, 116, 62)],
    },
    {
        "id": "rural-china",
        "label": "Chinese Village Drama",
        "prompt": "cinematic still from a Chinese rural family drama, misty mountains, "
                  "wooden houses, terraced fields, hanfu-inspired clothing, soft morning haze, "
                  "painterly realism, warm and gentle lighting",
        "palette": [(24, 34, 30), (60, 82, 66), (176, 152, 96)],
    },
    {
        "id": "modern-thriller",
        "label": "Modern Thriller",
        "prompt": "cinematic modern thriller still, cold teal and amber grade, "
                  "hard rim light, rain-slick streets, high contrast, shallow depth of field",
        "palette": [(10, 16, 24), (24, 56, 72), (196, 122, 44)],
    },
    {
        "id": "fantasy",
        "label": "Dark Fantasy",
        "prompt": "cinematic dark fantasy concept art, volumetric god rays, "
                  "ancient stone architecture, mist, embers in the air, epic scale, highly detailed",
        "palette": [(14, 12, 22), (44, 34, 62), (150, 108, 74)],
    },
    {
        "id": "watercolor",
        "label": "Watercolor Storybook",
        "prompt": "soft watercolor storybook illustration, visible paper texture, "
                  "gentle washes of color, delicate ink linework, whimsical and warm",
        "palette": [(246, 238, 226), (196, 176, 150), (120, 132, 118)],
    },
    {
        "id": "cinematic-realism",
        "label": "Cinematic Realism (modern, natural)",
        "prompt": "cinematic realism still, natural available light, modern everyday setting, "
                  "muted natural palette, shallow depth of field, 35mm documentary look",
        "palette": [(26, 28, 30), (74, 80, 86), (196, 178, 150)],
    },
    {
        "id": "noir-bw",
        "label": "Classic Noir (black & white)",
        "prompt": "classic black-and-white film noir still, hard directional shadows, "
                  "venetian blind light, 1940s mood, high contrast monochrome, 35mm grain",
        "palette": [(8, 8, 10), (72, 72, 76), (208, 208, 208)],
    },
    {
        "id": "neon-scifi",
        "label": "Neon Sci-Fi (cyberpunk)",
        "prompt": "cinematic neon science-fiction still, rain-slick cyberpunk street, "
                  "teal and magenta neon, chrome reflections, volumetric haze, anamorphic lens",
        "palette": [(4, 6, 16), (28, 40, 96), (46, 224, 255)],
    },
]

ASPECTS = {
    "16:9": {"label": "16:9 · YouTube (1920×1080)", "w": 1920, "h": 1080},
    "9:16": {"label": "9:16 · Shorts/Reels (1080×1920)", "w": 1080, "h": 1920},
    "1:1": {"label": "1:1 · Square (1080×1080)", "w": 1080, "h": 1080},
}


@dataclass
class Settings:
    """Runtime settings, all overridable with environment variables."""

    # Pollinations is the only AI backend: free, anonymous, no API key. There is
    # no paid provider wired up at all.
    llm_provider: str = os.getenv("LLM_PROVIDER", "pollinations")
    llm_fallback: str = os.getenv("LLM_FALLBACK", "")
    pollinations_text_url: str = os.getenv(
        "POLLINATIONS_TEXT_URL", "https://text.pollinations.ai/openai")
    pollinations_models_url: str = os.getenv(
        "POLLINATIONS_MODELS_URL", "https://text.pollinations.ai/models")
    pollinations_model: str = os.getenv("POLLINATIONS_MODEL", "openai-fast")
    # Extra model ids tried after the primary one, comma separated.
    pollinations_models: str = os.getenv("POLLINATIONS_MODELS", "")
    pollinations_image_url: str = os.getenv(
        "POLLINATIONS_IMAGE_URL", "https://image.pollinations.ai/prompt")
    pollinations_image_model: str = os.getenv("POLLINATIONS_IMAGE_MODEL", "")
    pollinations_referrer: str = os.getenv("POLLINATIONS_REFERRER", "storyreel-studio")
    image_provider: str = os.getenv("IMAGE_PROVIDER", "pollinations")
    # A container without the ffmpeg package can point this at a static build.
    ffmpeg_dir: str = os.getenv("FFMPEG_DIR", "")
    # The anonymous image endpoint allows one image every 45 seconds per IP.
    image_min_interval: float = float(os.getenv("IMAGE_MIN_INTERVAL", "45"))
    max_scenes: int = int(os.getenv("MAX_SCENES", "80"))


settings = Settings()
