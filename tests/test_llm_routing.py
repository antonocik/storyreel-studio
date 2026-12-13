"""Provider routing: Pollinations is the only backend and it needs no key."""
import httpx
import pytest

from app import llm
from app.config import settings


def test_default_provider_is_pollinations(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "pollinations")
    assert llm.provider_name() == "pollinations"


@pytest.mark.parametrize("value", ["auto", "ai", ""])
def test_alias_provider_names_resolve_to_pollinations(monkeypatch, value):
    monkeypatch.setattr(settings, "llm_provider", value)
    assert llm.provider_name() == "pollinations"


def test_leftover_keyed_provider_degrades_to_pollinations(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    assert llm.provider_name() == "pollinations"


def test_chain_skips_a_fallback_that_is_already_primary(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "pollinations")
    monkeypatch.setattr(settings, "llm_fallback", "pollinations")
    assert llm.provider_chain() == ["pollinations"]


def test_chain_without_fallback_is_single_provider(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "pollinations")
    monkeypatch.setattr(settings, "llm_fallback", "")
    assert llm.provider_chain() == ["pollinations"]


def test_chain_appends_the_offline_fallback(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "pollinations")
    monkeypatch.setattr(settings, "llm_fallback", "offline")
    assert llm.provider_chain() == ["pollinations", "offline"]


def test_chain_ignores_a_retired_provider_name(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "pollinations")
    monkeypatch.setattr(settings, "llm_fallback", "gemini")
    assert llm.provider_chain() == ["pollinations"]


def test_quota_and_auth_failures_are_permanent():
    quota = httpx.Response(429, json={"error": {"code": "credit_balance_exhausted"}})
    auth = httpx.Response(401, json={"error": {"code": "invalid_api_key"}})
    busy = httpx.Response(503, text="upstream busy")
    rate_limit = httpx.Response(429, json={"error": {"code": "rate_limit_exceeded"}})
    assert llm._permanent(quota) is True
    assert llm._permanent(auth) is True
    assert llm._permanent(busy) is False
    assert llm._permanent(rate_limit) is False


def test_models_include_the_configured_extras(monkeypatch):
    monkeypatch.setattr(settings, "pollinations_model", "openai-fast")
    monkeypatch.setattr(settings, "pollinations_models", "openai, openai-fast, gpt-oss")
    assert llm._models("pollinations") == ["openai-fast", "openai", "gpt-oss"]


def test_retired_provider_has_no_models():
    assert llm._models("gemini") == []


def test_request_spec_is_openai_compatible_and_keyless(monkeypatch):
    monkeypatch.setattr(settings, "pollinations_text_url", "https://text.pollinations.ai/openai")
    url, headers, payload = llm._request_spec(
        "pollinations", "openai-fast", [{"role": "user", "content": "hi"}], 0.9, 100)
    assert url == "https://text.pollinations.ai/openai"
    assert "Authorization" not in headers
    assert headers["Content-Type"] == "application/json"
    assert payload == {
        "model": "openai-fast",
        "messages": [{"role": "user", "content": "hi"}],
        "temperature": 0.9,
        "max_tokens": 100,
    }


def test_offline_provider_has_no_request_spec():
    with pytest.raises(llm.ScriptError):
        llm._request_spec("offline", "openai-fast", [], 0.9, 100)


def test_sleep_for_reads_retry_after_from_the_body():
    resp = httpx.Response(402, json={"error": {"message": "Free limit reached. Retry after 37s."}})
    assert llm._sleep_for(resp, 0) == 39


def test_free_limit_402_waits_then_retries(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "pollinations")
    monkeypatch.setattr(settings, "llm_fallback", "")
    monkeypatch.setattr(settings, "pollinations_models", "")
    calls = {"count": 0}
    sleeps = []

    def handler(url, payload=None):
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(402, json={"error": {
                "code": "FREE_LIMIT",
                "message": "Free limit reached: 1 reply every 45 seconds. Retry after 37s.",
            }})
        return httpx.Response(200, json={"choices": [{"message": {"content": "Halo"}}]})

    _fake_transport(monkeypatch, handler)
    monkeypatch.setattr(llm.time, "sleep", lambda seconds: sleeps.append(seconds))
    assert llm._chat([{"role": "user", "content": "hi"}], retries=3) == "Halo"
    assert sleeps == [39]


def test_sleep_for_reads_the_retry_after_header():
    resp = httpx.Response(429, headers={"retry-after": "12"})
    assert llm._sleep_for(resp, 0) == 12


def _fake_transport(monkeypatch, handler):
    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def post(self, url, json=None, headers=None):
            return handler(url, json)

    monkeypatch.setattr(llm.httpx, "Client", FakeClient)


def test_chat_returns_the_openai_message_content(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "pollinations")
    monkeypatch.setattr(settings, "llm_fallback", "")
    seen = {}

    def handler(url, payload=None):
        seen["url"] = url
        seen["model"] = payload["model"]
        return httpx.Response(200, json={"choices": [{"message": {"content": "Halo"}}]})

    _fake_transport(monkeypatch, handler)
    assert llm._chat([{"role": "user", "content": "hi"}], retries=1) == "Halo"
    assert seen == {"url": settings.pollinations_text_url, "model": settings.pollinations_model}


def test_drained_model_hands_over_to_the_next_one(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "pollinations")
    monkeypatch.setattr(settings, "llm_fallback", "")
    monkeypatch.setattr(settings, "pollinations_model", "openai-fast")
    monkeypatch.setattr(settings, "pollinations_models", "gpt-oss")
    seen = []

    def handler(url, payload=None):
        seen.append(payload["model"])
        if payload["model"] == "gpt-oss":
            return httpx.Response(200, json={"choices": [{"message": {"content": "Halo"}}]})
        return httpx.Response(404, json={"error": {"message": "model not found"}})

    _fake_transport(monkeypatch, handler)
    assert llm._chat([{"role": "user", "content": "hi"}], retries=1) == "Halo"
    assert seen == ["openai-fast", "gpt-oss"]


def test_rejected_key_does_not_switch_models(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "pollinations")
    monkeypatch.setattr(settings, "llm_fallback", "")
    monkeypatch.setattr(settings, "pollinations_model", "openai-fast")
    monkeypatch.setattr(settings, "pollinations_models", "gpt-oss")
    seen = []

    def handler(url, payload=None):
        seen.append(payload["model"])
        return httpx.Response(401, json={"error": {"code": "invalid_api_key"}})

    _fake_transport(monkeypatch, handler)
    with pytest.raises(llm.ScriptError):
        llm._chat([{"role": "user", "content": "hi"}], retries=1)
    assert seen == ["openai-fast"]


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


class _FakeResponse:
    def __init__(self, status_code: int, text: str = "") -> None:
        self.status_code = status_code
        self.text = text
        self.headers: dict[str, str] = {}


def _fake_client(monkeypatch, response, seen: dict | None = None):
    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc) -> None:
            return None

        def get(self, url, headers=None, **kwargs):
            if seen is not None:
                seen["url"] = url
                seen["headers"] = headers or {}
            return response

    monkeypatch.setattr(llm.httpx, "Client", FakeClient)


def test_pollinations_probe_reports_ok_without_any_key(monkeypatch):
    seen: dict = {}
    _fake_client(monkeypatch, _FakeResponse(200, "[]"), seen)
    llm._POLLINATIONS["checked"] = 0.0
    assert llm.pollinations_status() == "ok"
    assert seen["url"] == settings.pollinations_models_url
    assert "Authorization" not in seen["headers"]


def test_pollinations_probe_reports_down_when_unreachable(monkeypatch):
    _fake_client(monkeypatch, _FakeResponse(503))
    llm._POLLINATIONS["checked"] = 0.0
    assert llm.pollinations_status() == "down"
