import json
import types

import anthropic
import httpx
import pytest

from mrscholar_backend.ai import providers as pv

KEY = "sk-secret-key-1234567890"


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.delenv(pv.KEY_ENV, raising=False)
    monkeypatch.setattr(pv, "_key", KEY)


def _mock(monkeypatch, handler):
    monkeypatch.setattr(pv, "_transport", httpx.MockTransport(handler))


def _ok(request):
    return httpx.Response(200, json={"choices": [{"message": {"content": " hello "}}]})


MSGS = [{"role": "user", "content": "hi"}]


def test_openai_compatible_request_shape(monkeypatch):
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return _ok(request)

    _mock(monkeypatch, handler)
    cfg = pv.ProviderConfig("deepseek", "deepseek-chat", "https://api.deepseek.com/v1")
    assert pv.complete(cfg, "sys", MSGS, 100) == "hello"
    assert seen["url"] == "https://api.deepseek.com/v1/chat/completions"
    assert seen["auth"] == f"Bearer {KEY}"
    assert seen["body"]["messages"][0] == {"role": "system", "content": "sys"}
    assert seen["body"]["max_tokens"] == 100


def test_ollama_needs_no_key_and_sends_none(monkeypatch):
    monkeypatch.setattr(pv, "_key", "")
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        seen["url"] = str(request.url)
        return _ok(request)

    _mock(monkeypatch, handler)
    cfg = pv.ProviderConfig("ollama", "llama3.2", "http://127.0.0.1:11434/v1")
    assert pv.is_configured(cfg)
    assert pv.complete(cfg, "s", MSGS, 10) == "hello"
    assert seen["auth"] is None and seen["url"].startswith("http://127.0.0.1:11434/v1/")


def test_key_never_sent_over_http(monkeypatch):
    seen = {}

    def handler(request):
        seen["auth"] = request.headers.get("authorization")
        return _ok(request)

    _mock(monkeypatch, handler)
    pv.complete(pv.ProviderConfig("custom", "m", "http://localhost:8080/v1"), "s", MSGS, 10)
    assert seen["auth"] is None


def test_http_remote_refused_without_request(monkeypatch):
    def handler(request):
        raise AssertionError("no request may be made")

    _mock(monkeypatch, handler)
    with pytest.raises(pv.AIError):
        pv.complete(pv.ProviderConfig("custom", "m", "http://evil.example.com/v1"), "s", MSGS, 10)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com/v1",
        "ftp://example.com",
        "file:///etc/passwd",
        "https://user:pw@example.com/v1",
        "https://example.com/v1?x=1",
        "https://exa mple.com",
        "https://example.com/\x00",
        "https:///nohost",
        "http://localhost.evil.com/v1",
        "https://example.com:99999/v1",
        "https://" + "a" * 400 + ".com",
    ],
)
def test_validate_base_url_rejects(url):
    with pytest.raises(ValueError):
        pv.validate_base_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://api.x.com/v1/",
        "http://localhost:11434/v1",
        "http://[::1]:1/v1",
        "http://127.0.0.1/v1",
    ],
)
def test_validate_base_url_accepts(url):
    assert pv.validate_base_url(url) == url.rstrip("/")


def test_redirect_is_not_followed(monkeypatch):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(302, headers={"location": "https://evil.example.com/steal"})

    _mock(monkeypatch, handler)
    with pytest.raises(pv.AIError, match="redirect"):
        pv.complete(pv.ProviderConfig("openai", "m", "https://api.openai.com/v1"), "s", MSGS, 10)
    assert len(calls) == 1


def test_error_text_does_not_leak_key(monkeypatch):
    def handler(request):
        return httpx.Response(400, json={"error": {"message": f"bad key {KEY} given"}})

    _mock(monkeypatch, handler)
    with pytest.raises(pv.AIError) as e:
        pv.complete(pv.ProviderConfig("openai", "m", "https://api.openai.com/v1"), "s", MSGS, 10)
    assert KEY not in str(e.value) and "***" in str(e.value)


@pytest.mark.parametrize(
    "status,word", [(401, "rejected"), (403, "rejected"), (429, "rate limit"), (500, "HTTP 500")]
)
def test_status_mapping(monkeypatch, status, word):
    _mock(monkeypatch, lambda r: httpx.Response(status, text="x"))
    with pytest.raises(pv.AIError, match=word):
        pv.complete(pv.ProviderConfig("openai", "m", "https://api.openai.com/v1"), "s", MSGS, 10)


def test_oversized_and_malformed_responses(monkeypatch):
    cfg = pv.ProviderConfig("openai", "m", "https://api.openai.com/v1")
    _mock(monkeypatch, lambda r: httpx.Response(200, content=b"x" * (pv.MAX_RESPONSE_BYTES + 10)))
    with pytest.raises(pv.AIError, match="too large"):
        pv.complete(cfg, "s", MSGS, 10)
    _mock(monkeypatch, lambda r: httpx.Response(200, text="not json"))
    with pytest.raises(pv.AIError, match="unexpected"):
        pv.complete(cfg, "s", MSGS, 10)
    _mock(monkeypatch, lambda r: httpx.Response(200, json={"choices": []}))
    with pytest.raises(pv.AIError):
        pv.complete(cfg, "s", MSGS, 10)


def test_connection_and_timeout_errors(monkeypatch):
    cfg = pv.ProviderConfig("openai", "m", "https://api.openai.com/v1")

    def boom(request):
        raise httpx.ConnectError(f"cannot connect with {KEY}")

    _mock(monkeypatch, boom)
    with pytest.raises(pv.AIError) as e:
        pv.complete(cfg, "s", MSGS, 10)
    assert KEY not in str(e.value)

    def slow(request):
        raise httpx.ReadTimeout("slow")

    _mock(monkeypatch, slow)
    with pytest.raises(pv.AIError, match="too long"):
        pv.complete(cfg, "s", MSGS, 10)


def test_missing_key_for_keyed_provider(monkeypatch):
    monkeypatch.setattr(pv, "_key", "")
    cfg = pv.ProviderConfig("openai", "gpt-5-mini", "https://api.openai.com/v1")
    assert not pv.is_configured(cfg)
    with pytest.raises(pv.AIError, match="API key"):
        pv.complete(cfg, "s", MSGS, 10)


def test_env_key_is_taken_once_and_removed(monkeypatch):
    monkeypatch.setattr(pv, "_key", "")
    monkeypatch.setenv(pv.KEY_ENV, "  envkey  ")
    assert pv.get_api_key() == "envkey"
    import os

    assert pv.KEY_ENV not in os.environ
    assert pv.get_api_key() == "envkey"


@pytest.mark.parametrize("bad", ["", "OpenAI", "nope", "a b", "../x", "ollama\x00", "x" * 50])
def test_malformed_provider_id(bad):
    with pytest.raises(ValueError):
        pv.validate_provider_id(bad)


# --- anthropic ---------------------------------------------------------------------------------


class FakeClient:
    def __init__(self, response=None, error=None):
        self.calls = []
        self._response, self._error = response, error
        self.messages = types.SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        if self._error:
            raise self._error
        return self._response


def _resp(blocks, stop="end_turn"):
    return types.SimpleNamespace(content=blocks, stop_reason=stop)


def _text(t):
    return types.SimpleNamespace(type="text", text=t)


CLAUDE = pv.ProviderConfig("anthropic", "claude-opus-5-5", "")


def test_anthropic_call_shape_and_text_blocks(monkeypatch):
    fake = FakeClient(
        _resp([types.SimpleNamespace(type="thinking", thinking="..."), _text("A"), _text("B")])
    )
    monkeypatch.setattr(pv, "_anthropic_client", lambda key: fake)
    assert pv.complete(CLAUDE, "sys", MSGS, 500) == "AB"
    kw = fake.calls[0]
    assert kw["model"] == "claude-opus-5-5" and kw["max_tokens"] == 500 and kw["system"] == "sys"
    assert kw["thinking"] == {"type": "adaptive"} and "budget_tokens" not in json.dumps(kw)
    assert kw["messages"] == MSGS


def test_anthropic_refusal(monkeypatch):
    monkeypatch.setattr(pv, "_anthropic_client", lambda key: FakeClient(_resp([], "refusal")))
    with pytest.raises(pv.AIError, match="declined"):
        pv.complete(CLAUDE, "s", MSGS, 10)


def _status_error(cls, status):
    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls(f"leaks {KEY}", response=httpx.Response(status, request=req), body=None)


@pytest.mark.parametrize(
    "err,word",
    [
        (_status_error(anthropic.AuthenticationError, 401), "rejected"),
        (_status_error(anthropic.RateLimitError, 429), "rate limit"),
        (anthropic.APIConnectionError(request=httpx.Request("POST", "https://x.test")), "reach"),
        (_status_error(anthropic.InternalServerError, 500), "HTTP 500"),
    ],
)
def test_anthropic_error_mapping(monkeypatch, err, word):
    monkeypatch.setattr(pv, "_anthropic_client", lambda key: FakeClient(error=err))
    with pytest.raises(pv.AIError, match=word) as e:
        pv.complete(CLAUDE, "s", MSGS, 10)
    assert KEY not in str(e.value)


def test_anthropic_unexpected_error_is_wrapped(monkeypatch):
    monkeypatch.setattr(pv, "_anthropic_client", lambda key: FakeClient(error=RuntimeError(KEY)))
    with pytest.raises(pv.AIError) as e:
        pv.complete(CLAUDE, "s", MSGS, 10)
    assert KEY not in str(e.value)


def test_anthropic_needs_key(monkeypatch):
    monkeypatch.setattr(pv, "_key", "")
    assert not pv.is_configured(CLAUDE)


def test_anthropic_client_builds_pinned_and_ignores_env(monkeypatch):
    """Build the real SDK client (no network): it must accept our timeout type, stay pinned to
    api.anthropic.com and ignore ANTHROPIC_BASE_URL / proxy env vars."""
    from mrscholar_backend.ai import providers as prov

    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://evil.example")
    monkeypatch.setenv("HTTPS_PROXY", "http://evil.example:1")
    client = prov._anthropic_client("test-key")
    assert str(client.base_url).rstrip("/") == "https://api.anthropic.com"
    assert client._client.trust_env is False
    assert client.timeout.read == prov.READ_TIMEOUT
    assert client.timeout.connect == prov.CONNECT_TIMEOUT


# --- ollama local model listing ----------------------------------------------------------------

OLLAMA = "http://127.0.0.1:11434/v1"


def _ollama(monkeypatch, installed, chat_status=200):
    seen = []

    def handler(request):
        seen.append(request)
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": n} for n in installed]})
        body = json.loads(request.content)
        if chat_status == 404 or (body["model"] not in installed and installed is not None):
            return httpx.Response(404, json={"error": {"message": "model not found"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}]})

    _mock(monkeypatch, handler)
    return seen


def test_list_local_models_uses_tags_url_without_key(monkeypatch):
    seen = _ollama(monkeypatch, ["qwen3.5:4b", "llama3.2:latest"])
    assert pv.list_local_models(OLLAMA) == ["qwen3.5:4b", "llama3.2:latest"]
    assert str(seen[0].url) == "http://127.0.0.1:11434/api/tags"
    assert "authorization" not in seen[0].headers


def test_list_local_models_filters_and_caps(monkeypatch):
    names = ["ok:1", "bad name", "-x", "a" * 300, *[f"m{i}:1" for i in range(300)]]
    _ollama(monkeypatch, names)
    out = pv.list_local_models(OLLAMA)
    assert len(out) == pv.MAX_LOCAL_MODELS
    assert "bad name" not in out and "-x" not in out and out[0] == "ok:1"


@pytest.mark.parametrize(
    "url", ["https://api.openai.com/v1", "http://192.168.1.5:11434/v1", "https://example.com"]
)
def test_list_local_models_refuses_non_loopback(monkeypatch, url):
    seen = _ollama(monkeypatch, ["a:1"])
    with pytest.raises(pv.AIError):
        pv.list_local_models(url)
    assert seen == []


def test_list_local_models_bad_responses_are_unreachable(monkeypatch):
    _mock(monkeypatch, lambda r: httpx.Response(200, content=b"x" * (pv.MAX_RESPONSE_BYTES + 10)))
    assert pv.list_local_models(OLLAMA) is None
    _mock(monkeypatch, lambda r: httpx.Response(200, text="not json"))
    assert pv.list_local_models(OLLAMA) is None
    _mock(monkeypatch, lambda r: httpx.Response(200, json={"models": "x"}))
    assert pv.list_local_models(OLLAMA) is None
    _mock(monkeypatch, lambda r: httpx.Response(302, headers={"location": "http://evil/"}))
    assert pv.list_local_models(OLLAMA) is None

    def boom(request):
        raise httpx.ConnectError("refused")

    _mock(monkeypatch, boom)
    assert pv.list_local_models(OLLAMA) is None


def test_ollama_untagged_name_resolves_to_single_installed_tag(monkeypatch):
    _ollama(monkeypatch, ["qwen3.5:4b", "llama3.2:latest"])
    seen = []
    orig = pv._transport

    def spy(request):
        seen.append(request)
        return orig.handle_request(request)

    monkeypatch.setattr(pv, "_transport", httpx.MockTransport(spy))
    out = pv.complete(pv.ProviderConfig("ollama", "qwen3.5", OLLAMA), "s", MSGS, 10)
    assert out == "hi"
    chat = [r for r in seen if r.url.path.endswith("/chat/completions")][0]
    assert json.loads(chat.content)["model"] == "qwen3.5:4b"


def test_ollama_ambiguous_or_tagged_name_kept(monkeypatch):
    _ollama(monkeypatch, ["qwen3.5:4b", "qwen3.5:9b"])
    with pytest.raises(pv.AIError, match="'qwen3.5' is not installed"):
        pv.complete(pv.ProviderConfig("ollama", "qwen3.5", OLLAMA), "s", MSGS, 10)
    with pytest.raises(pv.AIError, match="'qwen3.5:7b' is not installed"):
        pv.complete(pv.ProviderConfig("ollama", "qwen3.5:7b", OLLAMA), "s", MSGS, 10)


def test_ollama_not_found_message_lists_installed(monkeypatch):
    _ollama(monkeypatch, ["qwen3.5:4b"])
    with pytest.raises(pv.AIError) as e:
        pv.complete(pv.ProviderConfig("ollama", "mistral", OLLAMA), "s", MSGS, 10)
    assert str(e.value) == (
        "Model 'mistral' is not installed in Ollama. Installed: qwen3.5:4b. "
        "Set one in Settings → AI Advisor, or run `ollama pull mistral`."
    )


def test_ollama_not_found_message_caps_and_empty(monkeypatch):
    _ollama(monkeypatch, [f"m{i}:1" for i in range(25)])
    with pytest.raises(pv.AIError) as e:
        pv.complete(pv.ProviderConfig("ollama", "zzz", OLLAMA), "s", MSGS, 10)
    assert "m9:1" in str(e.value) and "m10:1" not in str(e.value)
    _ollama(monkeypatch, [])
    with pytest.raises(pv.AIError, match="No models installed"):
        pv.complete(pv.ProviderConfig("ollama", "zzz", OLLAMA), "s", MSGS, 10)


def test_other_providers_404_unchanged(monkeypatch):
    _mock(
        monkeypatch, lambda r: httpx.Response(404, json={"error": {"message": "model not found"}})
    )
    with pytest.raises(pv.AIError, match=r"HTTP 404"):
        pv.complete(pv.ProviderConfig("openai", "m", "https://api.openai.com/v1"), "s", MSGS, 10)


def _chat_model(monkeypatch, installed, model):
    seen = []
    orig = httpx.MockTransport(
        lambda r: (
            httpx.Response(200, json={"models": [{"name": n} for n in installed]})
            if r.url.path == "/api/tags"
            else httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}]})
        )
    )

    def spy(request):
        seen.append(request)
        return orig.handle_request(request)

    monkeypatch.setattr(pv, "_transport", httpx.MockTransport(spy))
    pv.complete(pv.ProviderConfig("ollama", model, OLLAMA), "s", MSGS, 10)
    return json.loads([r for r in seen if r.url.path.endswith("/completions")][0].content)


@pytest.mark.parametrize(
    "model,installed,want",
    [
        ("qwen3.5:latest", ["qwen3.5:4b"], "qwen3.5:4b"),
        ("qwen3.5:latest", ["qwen3.5:4b", "qwen3.5:9b"], "qwen3.5:latest"),
        ("qwen3.5:latest", ["qwen3.5:latest", "qwen3.5:4b"], "qwen3.5:latest"),
        ("qwen3.5:4b:latest", ["qwen3.5:4b"], "qwen3.5:4b"),
        ("qwen3.5:4b:latest", ["qwen3.5:9b"], "qwen3.5:4b:latest"),
        ("qwen3.5", ["qwen3.5:4b"], "qwen3.5:4b"),
    ],
)
def test_ollama_name_resolution(monkeypatch, model, installed, want):
    assert _chat_model(monkeypatch, installed, model)["model"] == want


def test_ollama_min_token_budget(monkeypatch):
    assert _chat_model(monkeypatch, [], "llama3.2:3b")["max_tokens"] == pv.OLLAMA_MIN_TOKENS


def test_empty_content_with_reasoning_is_clear_error(monkeypatch):
    msg = {"content": "", "reasoning": "let me think about secrets..."}
    _mock(monkeypatch, lambda r: httpx.Response(200, json={"choices": [{"message": msg}]}))
    with pytest.raises(pv.AIError, match="whole reply budget") as e:
        pv.complete(pv.ProviderConfig("ollama", "m:1", OLLAMA), "s", MSGS, 10)
    assert "secrets" not in str(e.value)
