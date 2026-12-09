"""Provider routing: OpenAI first, pollinations when the paid key cannot answer."""
import httpx

from app import llm
from app.config import settings


def test_chain_prefers_openai_then_pollinations(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "openai")
    monkeypatch.setattr(settings, "llm_fallback", "pollinations")
    assert llm.provider_chain() == ["openai", "pollinations"]


def test_chain_skips_a_fallback_that_is_already_primary(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "pollinations")
    monkeypatch.setattr(settings, "llm_fallback", "pollinations")
    assert llm.provider_chain() == ["pollinations"]


def test_chain_without_fallback_is_single_provider(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "openai")
    monkeypatch.setattr(settings, "llm_fallback", "")
    assert llm.provider_chain() == ["openai"]


def test_quota_and_auth_failures_are_permanent():
    quota = httpx.Response(429, json={"error": {"code": "credit_balance_exhausted"}})
    auth = httpx.Response(401, json={"error": {"code": "invalid_api_key"}})
    busy = httpx.Response(503, text="upstream busy")
    rate_limit = httpx.Response(429, json={"error": {"code": "rate_limit_exceeded"}})
    assert llm._permanent(quota) is True
    assert llm._permanent(auth) is True
    assert llm._permanent(busy) is False
    assert llm._permanent(rate_limit) is False


def test_pollinations_never_receives_an_openai_model_id(monkeypatch):
    monkeypatch.setattr(settings, "llm_model", "gpt-4o-mini")
    monkeypatch.setattr(settings, "pollinations_model", "")
    assert llm._models("pollinations") == ["openai-fast", "openai"]
