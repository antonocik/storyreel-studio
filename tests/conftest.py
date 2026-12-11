"""Point the app at a throwaway data directory before it is imported."""
import os
import tempfile

import pytest

os.environ.setdefault("STORYREEL_DATA", tempfile.mkdtemp(prefix="storyreel-tests-"))

from app.config import settings  # noqa: E402 - imported after the data dir is set


@pytest.fixture(autouse=True)
def _no_local_provider_keys(monkeypatch):
    """Keep provider routing tests independent of the developer's .env."""
    monkeypatch.setattr(settings, "llm_provider", "auto")
    monkeypatch.setattr(settings, "llm_fallback", "")
    monkeypatch.setattr(settings, "freellm_base_url", "")
    monkeypatch.setattr(settings, "freellm_api_key", "")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")
