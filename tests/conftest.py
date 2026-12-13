"""Point the app at a throwaway data directory before it is imported."""
import os
import tempfile

import pytest

os.environ.setdefault("STORYREEL_DATA", tempfile.mkdtemp(prefix="storyreel-tests-"))

from app.config import settings  # noqa: E402 - imported after the data dir is set


@pytest.fixture(autouse=True)
def _no_remote_provider_state(monkeypatch):
    """Keep provider routing tests independent of the developer's .env."""
    monkeypatch.setattr(settings, "llm_provider", "pollinations")
    monkeypatch.setattr(settings, "llm_fallback", "")
    monkeypatch.setattr(settings, "pollinations_model", "openai-fast")
    monkeypatch.setattr(settings, "pollinations_models", "")
    monkeypatch.setattr(settings, "pollinations_image_model", "")
    monkeypatch.setattr(settings, "image_provider", "pollinations")
