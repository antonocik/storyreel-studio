"""Provider routing: free backends first, paid ones only when asked for."""
import httpx
import pytest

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


def test_leftover_openai_provider_degrades_to_a_free_one(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "openai")
    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    monkeypatch.setattr(llm, "ollama_available", lambda: False)
    assert llm.provider_name() == "gemini"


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
    monkeypatch.setattr(settings, "gemini_text_fallbacks", "")
    monkeypatch.setattr(settings, "groq_model", "llama-3.3-70b-versatile")
    monkeypatch.setattr(settings, "ollama_model", "llama3.2")
    assert llm._models("gemini") == ["gemini-2.5-flash"]
    assert llm._models("groq") == ["llama-3.3-70b-versatile"]
    assert llm._models("ollama") == ["llama3.2"]


def test_gemini_lists_lighter_models_after_the_primary(monkeypatch):
    monkeypatch.setattr(settings, "gemini_text_model", "gemini-3.5-flash")
    monkeypatch.setattr(settings, "gemini_text_fallbacks", "gemini-3.5-flash-lite, gemini-3.5-flash")
    assert llm._models("gemini") == ["gemini-3.5-flash", "gemini-3.5-flash-lite"]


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


def test_drained_gemini_model_hands_over_to_the_next_one(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "llm_fallback", "")
    monkeypatch.setattr(settings, "gemini_text_model", "gemini-3.5-flash")
    monkeypatch.setattr(settings, "gemini_text_fallbacks", "gemini-3.5-flash-lite")
    seen = []

    def handler(url, payload=None):
        seen.append(url)
        if "gemini-3.5-flash-lite" in url:
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Halo"}]}}]})
        return httpx.Response(429, json={"error": {
            "code": 429, "status": "RESOURCE_EXHAUSTED",
            "message": "You exceeded your current quota, please check your plan"}})

    _fake_transport(monkeypatch, handler)
    assert llm._chat([{"role": "user", "content": "hi"}], retries=1) == "Halo"
    assert len(seen) == 2 and "gemini-3.5-flash-lite" in seen[-1]


def test_thinking_rejection_is_retried_on_the_same_attempt(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "llm_fallback", "")
    monkeypatch.setattr(settings, "gemini_text_model", "gemini-3.5-flash-lite")
    monkeypatch.setattr(settings, "gemini_text_fallbacks", "")
    payloads = []

    def handler(url, payload=None):
        payloads.append(payload)
        if "thinkingConfig" in payload.get("generationConfig", {}):
            return httpx.Response(400, json={"error": {
                "code": 400, "status": "INVALID_ARGUMENT",
                "message": "Request contains an invalid argument."}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Halo"}]}}]})

    _fake_transport(monkeypatch, handler)
    assert llm._chat([{"role": "user", "content": "hi"}], retries=1) == "Halo"
    assert len(payloads) == 2
    assert "thinkingConfig" not in payloads[-1]["generationConfig"]


def test_rejected_key_does_not_switch_models(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "llm_fallback", "")
    monkeypatch.setattr(settings, "gemini_text_model", "gemini-3.5-flash")
    monkeypatch.setattr(settings, "gemini_text_fallbacks", "gemini-3.5-flash-lite")
    seen = []

    def handler(url, payload=None):
        seen.append(url)
        return httpx.Response(401, json={"error": {"code": "invalid_api_key"}})

    _fake_transport(monkeypatch, handler)
    with pytest.raises(llm.ScriptError):
        llm._chat([{"role": "user", "content": "hi"}], retries=1)
    assert len(seen) == 1


def test_ollama_request_carries_no_credentials(monkeypatch):
    monkeypatch.setattr(settings, "ollama_base_url", "http://127.0.0.1:11434")
    url, headers, payload = llm._request_spec("ollama", "llama3.2", [{"role": "user", "content": "hi"}], 0.9, 100)
    assert url == "http://127.0.0.1:11434/v1/chat/completions"
    assert headers == {}
    assert payload["model"] == "llama3.2"


def test_freellm_request_uses_the_router_v1_endpoint(monkeypatch):
    monkeypatch.setattr(settings, "freellm_base_url", "https://router.example/v1")
    monkeypatch.setattr(settings, "freellm_api_key", "freellm-abc")
    url, headers, payload = llm._request_spec(
        "freellm", "auto", [{"role": "user", "content": "hi"}], 0.9, 100)
    assert url == "https://router.example/v1/chat/completions"
    assert headers["Authorization"] == "Bearer freellm-abc"
    assert payload["model"] == "auto"


def test_freellm_stays_out_of_the_chain_without_an_address(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "auto")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(settings, "freellm_base_url", "")
    monkeypatch.setattr(settings, "freellm_api_key", "freellm-abc")
    monkeypatch.setattr(llm, "ollama_available", lambda: False)
    assert llm.freellm_available() is False
    assert llm.provider_name() == "ollama"


def test_freellm_without_an_address_names_the_missing_setting(monkeypatch):
    monkeypatch.setattr(settings, "freellm_base_url", "")
    with pytest.raises(llm.ScriptError) as excinfo:
        llm._request_spec("freellm", "auto", [{"role": "user", "content": "hi"}], 0.9, 100)
    assert "FREELLM_BASE_URL" in str(excinfo.value)


def test_freellm_models_include_the_configured_extras(monkeypatch):
    monkeypatch.setattr(settings, "freellm_model", "auto")
    monkeypatch.setattr(settings, "freellm_models", "auto:fast, auto:smart, auto")
    assert llm._models("freellm") == ["auto", "auto:fast", "auto:smart"]


def test_auto_uses_freellm_when_the_router_is_up(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "auto")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(settings, "freellm_api_key", "freellm-abc")
    monkeypatch.setattr(llm, "ollama_available", lambda: False)
    monkeypatch.setattr(llm, "freellm_available", lambda: True)
    assert llm.provider_name() == "freellm"


def test_auto_skips_freellm_without_a_key(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "auto")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(settings, "freellm_api_key", "")
    monkeypatch.setattr(llm, "ollama_available", lambda: False)
    assert llm.provider_name() == "ollama"


def test_dead_freellm_port_hands_over_to_the_next_provider(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "freellm")
    monkeypatch.setattr(settings, "llm_fallback", "gemini")
    monkeypatch.setattr(settings, "freellm_base_url", "http://127.0.0.1:9/v1")
    monkeypatch.setattr(settings, "freellm_api_key", "freellm-abc")
    monkeypatch.setattr(settings, "gemini_api_key", "g-key")
    monkeypatch.setattr(settings, "gemini_text_model", "gemini-3.5-flash-lite")
    monkeypatch.setattr(settings, "gemini_text_fallbacks", "")
    seen = []

    def handler(url, payload=None):
        seen.append(url)
        if "freellm" in url or url.startswith("http://127.0.0.1:9"):
            raise httpx.ConnectError("connection refused")
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Halo"}]}}]})

    _fake_transport(monkeypatch, handler)
    assert llm._chat([{"role": "user", "content": "hi"}], retries=1) == "Halo"
    assert len(seen) == 2


def test_freellm_router_answers_over_real_http(monkeypatch):
    import json as jsonlib
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802 - http.server naming
            length = int(self.headers.get("content-length", 0))
            body = jsonlib.loads(self.rfile.read(length) or b"{}")
            seen["path"] = self.path
            seen["auth"] = self.headers.get("authorization")
            seen["model"] = body.get("model")
            payload = jsonlib.dumps({"choices": [{"message": {"content": "Halo"}}]}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        port = server.server_address[1]
        monkeypatch.setattr(settings, "llm_provider", "freellm")
        monkeypatch.setattr(settings, "llm_fallback", "")
        monkeypatch.setattr(settings, "freellm_base_url", f"http://127.0.0.1:{port}/v1")
        monkeypatch.setattr(settings, "freellm_api_key", "freellm-test")
        monkeypatch.setattr(settings, "freellm_model", "auto")
        assert llm._chat([{"role": "user", "content": "hi"}], retries=1) == "Halo"
    finally:
        server.shutdown()
        server.server_close()
    assert seen == {"path": "/v1/chat/completions", "auth": "Bearer freellm-test", "model": "auto"}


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


def test_router_probe_sends_the_unified_key(monkeypatch):
    monkeypatch.setattr(settings, "freellm_base_url", "https://router.example/v1")
    monkeypatch.setattr(settings, "freellm_api_key", "freellm-abc")
    seen: dict = {}
    _fake_client(monkeypatch, _FakeResponse(200), seen)
    llm._FREELLM["checked"] = 0.0
    assert llm.freellm_status() == "ok"
    assert seen["url"] == "https://router.example/v1/models"
    assert seen["headers"]["Authorization"] == "Bearer freellm-abc"


def test_router_probe_flags_a_rejected_key(monkeypatch):
    monkeypatch.setattr(settings, "freellm_base_url", "https://router.example/v1")
    monkeypatch.setattr(settings, "freellm_api_key", "freellm-wrong")
    _fake_client(monkeypatch, _FakeResponse(401, '{"error":"Invalid API key"}'))
    llm._FREELLM["checked"] = 0.0
    assert llm.freellm_status() == "key"
    assert llm.freellm_available() is False


def test_router_probe_flags_a_dead_port(monkeypatch):
    class DeadClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc) -> None:
            return None

        def get(self, *args, **kwargs):
            raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(llm.httpx, "Client", DeadClient)
    llm._FREELLM["checked"] = 0.0
    assert llm.freellm_status() == "down"
    assert llm.provider_state() == "down"


def test_rejected_key_gets_a_router_specific_message(monkeypatch):
    monkeypatch.setattr(settings, "freellm_base_url", "http://127.0.0.1:3001/v1")
    error = llm._busy_error(401, '{"error":"Invalid API key"}', "freellm")
    assert "FREELLM_API_KEY" in str(error)
    assert "http://127.0.0.1:3001" in str(error)
    assert "ollama serve" not in str(error)
