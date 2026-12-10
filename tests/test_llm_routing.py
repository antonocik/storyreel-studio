"""Provider routing: free backends first, paid ones only when asked for."""
import httpx

from app import llm
from app.config import settings


def test_auto_prefers_a_running_ollama(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "auto")
    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    monkeypatch.setattr(settings, "groq_api_key", "q-key")
    monkeypatch.setattr(llm, "ollama_available", lambda: True)
    assert llm.provider_name() == "ollama"


def test_auto_uses_gemini_key_when_ollama_is_down(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "auto")
    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    monkeypatch.setattr(settings, "groq_api_key", "q-key")
    monkeypatch.setattr(llm, "ollama_available", lambda: False)
    assert llm.provider_name() == "gemini"


def test_auto_falls_back_to_groq_key(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "auto")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "q-key")
    monkeypatch.setattr(llm, "ollama_available", lambda: False)
    assert llm.provider_name() == "groq"


def test_auto_without_keys_points_at_ollama(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "auto")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(llm, "ollama_available", lambda: False)
    assert llm.provider_name() == "ollama"


def test_chain_skips_a_fallback_that_is_already_primary(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "ollama")
    monkeypatch.setattr(settings, "llm_fallback", "ollama")
    assert llm.provider_chain() == ["ollama"]


def test_chain_without_fallback_is_single_provider(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "groq")
    monkeypatch.setattr(settings, "llm_fallback", "")
    assert llm.provider_chain() == ["groq"]


def test_chain_appends_the_configured_fallback(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "ollama")
    monkeypatch.setattr(settings, "llm_fallback", "gemini")
    assert llm.provider_chain() == ["ollama", "gemini"]


def test_quota_and_auth_failures_are_permanent():
    quota = httpx.Response(429, json={"error": {"code": "credit_balance_exhausted"}})
    auth = httpx.Response(401, json={"error": {"code": "invalid_api_key"}})
    busy = httpx.Response(503, text="upstream busy")
    rate_limit = httpx.Response(429, json={"error": {"code": "rate_limit_exceeded"}})
    assert llm._permanent(quota) is True
    assert llm._permanent(auth) is True
    assert llm._permanent(busy) is False
    assert llm._permanent(rate_limit) is False


def test_each_free_provider_uses_its_own_model(monkeypatch):
    monkeypatch.setattr(settings, "gemini_text_model", "gemini-2.5-flash")
    monkeypatch.setattr(settings, "groq_model", "llama-3.3-70b-versatile")
    monkeypatch.setattr(settings, "ollama_model", "llama3.2")
    assert llm._models("gemini") == ["gemini-2.5-flash"]
    assert llm._models("groq") == ["llama-3.3-70b-versatile"]
    assert llm._models("ollama") == ["llama3.2"]


def test_ollama_request_carries_no_credentials(monkeypatch):
    monkeypatch.setattr(settings, "ollama_base_url", "http://127.0.0.1:11434")
    url, headers, payload = llm._request_spec("ollama", "llama3.2", [{"role": "user", "content": "hi"}], 0.9, 100)
    assert url == "http://127.0.0.1:11434/v1/chat/completions"
    assert headers == {}
    assert payload["model"] == "llama3.2"


def test_groq_request_uses_a_bearer_key(monkeypatch):
    monkeypatch.setattr(settings, "groq_base_url", "https://api.groq.com/openai/v1")
    monkeypatch.setattr(settings, "groq_api_key", "gsk-test")
    url, headers, _ = llm._request_spec("groq", "llama-3.3-70b-versatile", [{"role": "user", "content": "hi"}], 0.9, 100)
    assert url == "https://api.groq.com/openai/v1/chat/completions"
    assert headers["Authorization"] == "Bearer gsk-test"


def test_outline_accepts_the_scenes_alias():
    bible = {"scenes": [{"heading": "A", "narration": "Kalimat pertama."}]}
    chapters = llm._chapters_from(bible)
    assert chapters == [{"heading": "A", "narration": "Kalimat pertama.", "summary": "Kalimat pertama."}]


def test_outline_drops_items_without_a_summary():
    assert llm._chapters_from({"chapters": ["bukan dict", {}, {"heading": ""}]}) == []


def test_local_outline_fills_the_requested_chapter_count():
    brief = llm.Brief(premise="Penjual bakso", language="id", scenes=5)
    chapters = llm._local_outline(brief)
    assert len(chapters) == 5
    assert all(chapter["summary"] for chapter in chapters)
    assert chapters[0]["heading"] == "Babak 1"
