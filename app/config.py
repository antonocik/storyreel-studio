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

    # Free by default: a local Ollama needs no key, Gemini/Groq free tiers need a
    # key. There is no paid backend: OpenAI is not wired up at all.
    llm_provider: str = os.getenv("LLM_PROVIDER", "auto")
    llm_fallback: str = os.getenv("LLM_FALLBACK", "")
    groq_api_key: str = os.getenv("GROQ_API_KEY", "")
    groq_base_url: str = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
    groq_model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:14b")
    # FreeLLMAPI (github.com/tashfeenahmed/freellmapi) is a router that fans out
    # to dozens of free tiers behind one OpenAI-compatible /v1. There is no
    # default address on purpose: nothing is contacted until FREELLM_BASE_URL
    # names the instance the user actually runs.
    freellm_base_url: str = os.getenv("FREELLM_BASE_URL", "")
    freellm_api_key: str = os.getenv("FREELLM_API_KEY", "")
    freellm_model: str = os.getenv("FREELLM_MODEL", "auto")
    freellm_models: str = os.getenv("FREELLM_MODELS", "")
    freellm_image_model: str = os.getenv("FREELLM_IMAGE_MODEL", "auto")
    image_provider: str = os.getenv("IMAGE_PROVIDER", "auto")
    gemini_api_key: str = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY", "")
    gemini_base_url: str = os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")
    gemini_text_model: str = os.getenv("GEMINI_TEXT_MODEL", "gemini-3.5-flash")
    gemini_text_fallbacks: str = os.getenv(
        "GEMINI_TEXT_FALLBACKS", "gemini-3.5-flash-lite,gemini-flash-latest")
    gemini_image_model: str = os.getenv("GEMINI_IMAGE_MODEL", "gemini-2.5-flash-image")
    gemini_image_size: str = os.getenv("GEMINI_IMAGE_SIZE", "")
    gemini_thinking_budget: int = int(os.getenv("GEMINI_THINKING_BUDGET", "0"))
    # A container without the ffmpeg package can point this at a static build.
    ffmpeg_dir: str = os.getenv("FFMPEG_DIR", "")
    image_min_interval: float = float(os.getenv("IMAGE_MIN_INTERVAL", "7"))
    max_scenes: int = int(os.getenv("MAX_SCENES", "80"))

    @property
    def has_gemini(self) -> bool:
        return bool(self.gemini_api_key)


settings = Settings()
