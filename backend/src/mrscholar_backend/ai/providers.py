"""Multi-provider LLM layer. ``complete(cfg, system, messages, max_tokens) -> str``.

The API key comes from the environment (set by the desktop shell from the OS keychain) and is held
in memory only. It is never logged, returned or placed in an error message.
"""

from __future__ import annotations

import ipaddress
import os
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import anthropic
import httpx

KEY_ENV = "MRSCHOLAR_AI_API_KEY"
CONNECT_TIMEOUT = 10.0
READ_TIMEOUT = 120.0
MAX_RESPONSE_BYTES = 2_000_000
MAX_URL_LEN = 300
MAX_MODEL_LEN = 100
LIST_CONNECT_TIMEOUT = 3.0
LIST_READ_TIMEOUT = 5.0
MAX_LOCAL_MODELS = 200
MAX_LISTED_IN_ERROR = 10
OLLAMA_MIN_TOKENS = 4096
_MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+\-]{0,99}")
_ID_RE = re.compile(r"[a-z][a-z0-9_]{1,30}")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class AIError(Exception):
    """A provider call failed. The message is safe to show to the user."""


@dataclass(frozen=True)
class Preset:
    id: str
    label: str
    default_model: str
    base_url: str
    needs_key: bool
    kind: str = "openai"  # "openai" (chat/completions over httpx) or "anthropic" (official SDK)


PRESETS: dict[str, Preset] = {
    p.id: p
    for p in (
        Preset("ollama", "Ollama (local)", "llama3.2", "http://127.0.0.1:11434/v1", False),
        Preset("anthropic", "Claude (Anthropic)", "claude-opus-5-5", "", True, "anthropic"),
        Preset("openai", "OpenAI", "gpt-5-mini", "https://api.openai.com/v1", True),
        Preset("openrouter", "OpenRouter", "", "https://openrouter.ai/api/v1", True),
        Preset("deepseek", "DeepSeek", "deepseek-chat", "https://api.deepseek.com/v1", True),
        Preset(
            "qwen",
            "Qwen (Alibaba)",
            "qwen-plus",
            "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
            True,
        ),
        Preset(
            "moonshot",
            "Moonshot (Kimi)",
            "kimi-k2-0905-preview",
            "https://api.moonshot.ai/v1",
            True,
        ),
        Preset("zhipu", "Zhipu (GLM)", "glm-4.6", "https://open.bigmodel.cn/api/paas/v4", True),
        Preset(
            "gemini",
            "Google Gemini",
            "gemini-2.5-flash",
            "https://generativelanguage.googleapis.com/v1beta/openai",
            True,
        ),
        Preset("groq", "Groq", "", "https://api.groq.com/openai/v1", True),
        Preset("mistral", "Mistral", "", "https://api.mistral.ai/v1", True),
        Preset("custom", "Custom (OpenAI-compatible)", "", "", False),
    )
}


@dataclass(frozen=True)
class ProviderConfig:
    provider: str
    model: str
    base_url: str


# --- key handling -------------------------------------------------------------------------------

_key = ""  # taken from the environment on first use; the variable is then removed


def get_api_key() -> str:
    global _key
    env = os.environ.pop(KEY_ENV, None)
    if env is not None:
        _key = env.strip()
    return _key


def has_key() -> bool:
    return bool(get_api_key())


def _scrub(text: str) -> str:
    key = get_api_key()
    if key:
        text = text.replace(key, "***")
    return text


# --- validation ---------------------------------------------------------------------------------


def validate_provider_id(value: str) -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value) or value not in PRESETS:
        raise ValueError("unknown provider")
    return value


def validate_model(value: str) -> str:
    value = value.strip()
    if value and not _MODEL_RE.fullmatch(value):
        raise ValueError("invalid model name")
    return value


def validate_base_url(value: str) -> str:
    """https only; plain http is allowed for loopback hosts. Returns it without a trailing slash."""
    value = value.strip()
    if not value:
        return ""
    if len(value) > MAX_URL_LEN or any(ord(c) < 0x21 or ord(c) == 0x7F for c in value):
        raise ValueError("invalid base URL")
    try:
        parts = urlsplit(value)
        host = parts.hostname
        parts.port  # noqa: B018 - raises ValueError on a bad port
    except ValueError:
        raise ValueError("invalid base URL") from None
    if not host or parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("invalid base URL")
    if parts.scheme == "https":
        pass
    elif parts.scheme == "http":
        if not _is_local(host):
            raise ValueError("base URL must use https (http is allowed only for localhost)")
    else:
        raise ValueError("base URL must use https")
    return value.rstrip("/")


def _is_local(host: str) -> bool:
    if host.lower() in LOCAL_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def is_configured(cfg: ProviderConfig) -> bool:
    preset = PRESETS.get(cfg.provider)
    if preset is None or not cfg.model:
        return False
    if preset.needs_key and not has_key():
        return False
    return preset.kind == "anthropic" or bool(cfg.base_url or preset.base_url)


# --- calls --------------------------------------------------------------------------------------

_transport: httpx.BaseTransport | None = None  # tests inject httpx.MockTransport


def _anthropic_client(key: str) -> anthropic.Anthropic:
    # Pin the endpoint and ignore ambient env vars (ANTHROPIC_BASE_URL, proxies) so the key
    # only ever goes to Anthropic.
    return anthropic.Anthropic(
        api_key=key,
        base_url="https://api.anthropic.com",
        timeout=anthropic.Timeout(READ_TIMEOUT, connect=CONNECT_TIMEOUT),
        max_retries=1,
        http_client=anthropic.DefaultHttpxClient(trust_env=False),
    )


def complete(
    cfg: ProviderConfig, system: str, messages: list[dict[str, str]], max_tokens: int
) -> str:
    preset = PRESETS.get(cfg.provider)
    if preset is None:
        raise AIError("Unknown AI provider.")
    try:
        if preset.kind == "anthropic":
            return _complete_anthropic(cfg, system, messages, max_tokens)
        return _complete_openai(cfg, preset, system, messages, max_tokens)
    except AIError:
        raise
    except Exception:  # never let an unexpected failure leak internals
        raise AIError("The AI provider call failed unexpectedly.") from None


def _complete_anthropic(
    cfg: ProviderConfig, system: str, messages: list[dict[str, str]], max_tokens: int
) -> str:
    key = get_api_key()
    if not key:
        raise AIError("No API key is set. Add one in Settings and restart MrScholar.")
    client = _anthropic_client(key)
    try:
        resp = client.messages.create(
            model=cfg.model,
            max_tokens=max_tokens,
            system=system,
            messages=messages,  # type: ignore[arg-type]
            thinking={"type": "adaptive"},  # type: ignore[arg-type]
        )
    except anthropic.AuthenticationError:
        raise AIError("Claude rejected the API key. Check it in Settings.") from None
    except anthropic.RateLimitError:
        raise AIError("Claude rate limit reached. Try again in a moment.") from None
    except anthropic.APIConnectionError:
        raise AIError("Could not reach Claude. Check your internet connection.") from None
    except anthropic.APIStatusError as e:
        raise AIError(f"Claude returned an error (HTTP {int(e.status_code)}).") from None
    if getattr(resp, "stop_reason", None) == "refusal":
        raise AIError("Claude declined to answer this request.")
    text = "".join(
        b.text for b in (resp.content or []) if getattr(b, "type", None) == "text"
    ).strip()
    if not text:
        raise AIError("Claude returned an empty answer.")
    return text


def _complete_openai(
    cfg: ProviderConfig,
    preset: Preset,
    system: str,
    messages: list[dict[str, str]],
    max_tokens: int,
) -> str:
    try:
        base = validate_base_url(cfg.base_url or preset.base_url)
    except ValueError as e:
        raise AIError(str(e)) from None
    if not base:
        raise AIError("No base URL is set for this provider.")
    if preset.id == "ollama":
        cfg = _resolve_ollama_model(cfg, base)
        max_tokens = max(max_tokens, OLLAMA_MIN_TOKENS)  # thinking models spend budget on thought
    headers = {"Content-Type": "application/json"}
    key = get_api_key()
    if preset.needs_key and not key:
        raise AIError("No API key is set. Add one in Settings and restart MrScholar.")
    if key and base.startswith("https://"):  # a key is never sent over plain http
        headers["Authorization"] = f"Bearer {key}"
    body: dict[str, Any] = {
        "model": cfg.model,
        "messages": [{"role": "system", "content": system}, *messages],
        "max_tokens": max_tokens,
        "stream": False,
    }
    timeout = httpx.Timeout(READ_TIMEOUT, connect=CONNECT_TIMEOUT)
    try:
        with httpx.Client(
            transport=_transport, timeout=timeout, follow_redirects=False, trust_env=False
        ) as client:
            with client.stream(
                "POST", f"{base}/chat/completions", json=body, headers=headers
            ) as resp:
                data = _read_capped(resp)
                status = resp.status_code
    except httpx.TimeoutException:
        raise AIError("The AI provider took too long to answer.") from None
    except httpx.HTTPError:
        raise AIError(
            "Could not reach the AI provider. Check the address and your connection."
        ) from None
    if status in (301, 302, 303, 307, 308):
        raise AIError("The AI provider redirected the request, which is not allowed.")
    if status in (401, 403):
        raise AIError("The AI provider rejected the API key. Check it in Settings.")
    if status == 429:
        raise AIError("The AI provider rate limit was reached. Try again in a moment.")
    if status == 404 and preset.id == "ollama" and b"not found" in data.lower():
        raise AIError(_ollama_missing_message(cfg.model, base))
    if status >= 400:
        raise AIError(_status_message(status, data))
    return _parse_openai(data)


def _ollama_tags_url(base: str) -> str:
    base = base.rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]
    return f"{base}/api/tags"


def list_local_models(base_url: str) -> list[str] | None:
    """Names of the models installed in a local Ollama, or None if it is not reachable.

    Only loopback hosts are contacted (AIError otherwise). No API key is sent, redirects are not
    followed and the response size is capped.
    """
    try:
        base = validate_base_url(base_url)
        host = urlsplit(base).hostname or ""
    except ValueError:
        raise AIError("Invalid base URL.") from None
    if not base or not _is_local(host):
        raise AIError("Listing models is only allowed for a local (loopback) address.")
    timeout = httpx.Timeout(LIST_READ_TIMEOUT, connect=LIST_CONNECT_TIMEOUT)
    try:
        with httpx.Client(
            transport=_transport, timeout=timeout, follow_redirects=False, trust_env=False
        ) as client:
            with client.stream("GET", _ollama_tags_url(base)) as resp:
                status = resp.status_code
                data = _read_capped(resp)
    except (httpx.HTTPError, AIError):
        return None
    if status != 200:
        return None
    obj = _json(data)
    items = obj.get("models") if isinstance(obj, dict) else None
    if not isinstance(items, list):
        return None
    names: list[str] = []
    for item in items:
        name = item.get("name") if isinstance(item, dict) else None
        if isinstance(name, str) and _MODEL_RE.fullmatch(name) and name not in names:
            names.append(name)
            if len(names) >= MAX_LOCAL_MODELS:
                break
    return names


def _installed_or_empty(base: str) -> list[str]:
    try:
        return list_local_models(base) or []
    except AIError:
        return []


def pick_installed(model: str, installed: list[str]) -> str:
    """Map a sloppy Ollama model name to an installed one when that is unambiguous."""
    if model in installed:
        return model
    if model.endswith(":latest"):
        stem = model[: -len(":latest")]
        if stem in installed:  # "qwen3.5:4b:latest" -> "qwen3.5:4b"
            return stem
        family = stem.split(":")[0] if stem.count(":") == 0 else ""
    elif ":" not in model:
        family = model
    else:
        return model
    if not family:
        return model
    matches = [m for m in installed if m.startswith(f"{family}:")]
    return matches[0] if len(matches) == 1 else model


def _resolve_ollama_model(cfg: ProviderConfig, base: str) -> ProviderConfig:
    if ":" in cfg.model and not cfg.model.endswith(":latest"):
        return cfg  # an explicit tag: no listing call needed
    model = pick_installed(cfg.model, _installed_or_empty(base))
    return cfg if model == cfg.model else ProviderConfig(cfg.provider, model, cfg.base_url)


def _ollama_missing_message(model: str, base: str) -> str:
    names = _installed_or_empty(base)
    if names:
        shown = ", ".join(names[:MAX_LISTED_IN_ERROR])
        if len(names) > MAX_LISTED_IN_ERROR:
            shown += ", ..."
        installed = f"Installed: {shown}."
    else:
        installed = "No models installed."
    return (
        f"Model '{model}' is not installed in Ollama. {installed} "
        f"Set one in Settings \u2192 AI Advisor, or run `ollama pull {model}`."
    )


def _read_capped(resp: httpx.Response) -> bytes:
    chunks: list[bytes] = []
    size = 0
    for chunk in resp.iter_bytes():
        size += len(chunk)
        if size > MAX_RESPONSE_BYTES:
            raise AIError("The AI provider response was too large.")
        chunks.append(chunk)
    return b"".join(chunks)


def _json(data: bytes) -> Any:
    import json

    try:
        return json.loads(data)
    except ValueError:
        return None


def _status_message(status: int, data: bytes) -> str:
    detail = ""
    obj = _json(data)
    if isinstance(obj, dict):
        err = obj.get("error")
        msg = err.get("message") if isinstance(err, dict) else err
        if isinstance(msg, str):
            detail = _scrub(" ".join(msg.split()))[:200]
    base = f"The AI provider returned an error (HTTP {status})."
    return f"{base} {detail}".strip()


_REASONING_KEYS = ("reasoning", "reasoning_content")


def _parse_openai(data: bytes) -> str:
    obj = _json(data)
    try:
        content = obj["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise AIError("The AI provider sent an unexpected response.") from None
    if isinstance(content, list):
        content = "".join(
            p.get("text", "") for p in content if isinstance(p, dict) and p.get("type") == "text"
        )
    if not isinstance(content, str) or not content.strip():
        msg = obj["choices"][0]["message"]
        if any(isinstance(msg.get(k), str) and msg[k].strip() for k in _REASONING_KEYS):
            raise AIError(
                "The model used its whole reply budget on thinking and returned no answer. "
                "Try again or choose a non-thinking model."
            )
        raise AIError("The AI provider returned an empty answer.")
    return content.strip()
