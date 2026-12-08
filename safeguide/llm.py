"""LLM provider selection: OpenAI (ChatGPT), Anthropic (Claude) or GMS (an OpenAI-compatible gateway).

Environment variables (read from the process or the local ``.env``):

* ``LLM_PROVIDER``      ``openai`` | ``anthropic`` | ``gms``.  When unset, the
  first configured key wins in the order OPENAI_API_KEY, ANTHROPIC_API_KEY, GMS_KEY.
* ``LLM_MODEL``         optional chat model override for the active provider.
* ``OPENAI_API_KEY``    OpenAI key (chat + embeddings).
* ``ANTHROPIC_API_KEY`` Anthropic key (chat only; Anthropic has no embeddings API).
* ``GMS_KEY``           GMS gateway key (chat + embeddings, OpenAI compatible).
* ``GMS_BASE_URL``      GMS gateway base URL; required with ``GMS_KEY``.  It is
  configuration, not code, so the address is never committed.
* ``EMBEDDING_PROVIDER`` ``openai`` | ``gms``.  When unset, OpenAI is used if
  OPENAI_API_KEY is set, otherwise GMS.

Keys are never logged or included in raised error messages.
"""

from __future__ import annotations

import base64
import os
from dataclasses import dataclass

OPENAI_BASE_URL = "https://api.openai.com/v1/"

DEFAULT_MODELS = {
    "gms": "gpt-5.4-nano",
    "openai": "gpt-5.4-nano",
    "anthropic": "claude-opus-5-5",
}
KEY_NAMES = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "gms": "GMS_KEY"}
EMBEDDING_PROVIDERS = ("openai", "gms")


def _key(name: str) -> str:
    value = os.getenv(name, "").strip()
    return "" if not value or value.startswith("replace_") else value


def _gms_base_url() -> str:
    value = os.getenv("GMS_BASE_URL", "").strip()
    if not value.startswith("https://"):
        return ""
    return value if value.endswith("/") else value + "/"


def _base_url(provider: str) -> str:
    """OpenAI-compatible base URL; empty when the GMS address is not configured."""
    return _gms_base_url() if provider == "gms" else OPENAI_BASE_URL


def _missing(provider: str) -> str | None:
    """Name of the first required setting that is missing for ``provider``."""
    if not _key(KEY_NAMES[provider]):
        return KEY_NAMES[provider]
    if provider == "gms" and not _gms_base_url():
        return "GMS_BASE_URL"
    return None


def chat_provider() -> str:
    explicit = os.getenv("LLM_PROVIDER", "").strip().lower()
    if explicit:
        if explicit in {"chatgpt", "gpt"}:
            explicit = "openai"
        if explicit == "claude":
            explicit = "anthropic"
        if explicit not in KEY_NAMES:
            raise ValueError("LLM_PROVIDER must be openai, anthropic or gms")
        return explicit
    for provider in ("openai", "anthropic", "gms"):
        if _key(KEY_NAMES[provider]):
            return provider
    return "gms"


def chat_key_name() -> str:
    """The setting to ask for: the missing key, the GMS address, or the provider."""
    try:
        provider = chat_provider()
    except ValueError:
        return "LLM_PROVIDER"
    return _missing(provider) or KEY_NAMES[provider]


def has_chat_key() -> bool:
    try:
        return _missing(chat_provider()) is None
    except ValueError:
        return False


def embedding_provider() -> str:
    explicit = os.getenv("EMBEDDING_PROVIDER", "").strip().lower()
    if explicit:
        if explicit not in EMBEDDING_PROVIDERS:
            raise ValueError("EMBEDDING_PROVIDER must be openai or gms")
        return explicit
    return "openai" if _key("OPENAI_API_KEY") else "gms"


def embedding_endpoint() -> tuple[str, str]:
    """Return (url, key) for the OpenAI-compatible embeddings endpoint."""
    provider = embedding_provider()
    missing = _missing(provider)
    if missing:
        raise ValueError(f"{missing} is required for embeddings")
    return _base_url(provider) + "embeddings", _key(KEY_NAMES[provider])


def chat_model():
    """Return an object with ``invoke(messages) -> response.content`` for the active provider."""
    provider = chat_provider()
    missing = _missing(provider)
    if missing:
        raise ValueError(f"{missing} is required")
    key = _key(KEY_NAMES[provider])
    model = os.getenv("LLM_MODEL", "").strip() or DEFAULT_MODELS[provider]
    if provider == "anthropic":
        return ClaudeChat(model=model, api_key=key)
    from langchain_openai import ChatOpenAI

    return ChatOpenAI(model=model, api_key=key, base_url=_base_url(provider), timeout=30, max_retries=1)


@dataclass
class ChatResponse:
    content: str


class ClaudeChat:
    """Minimal ``invoke`` adapter over the official Anthropic SDK.

    Accepts the LangChain-style ``[(role, content), ...]`` messages used in this
    project, including OpenAI-style ``image_url`` data-URL blocks.
    """

    def __init__(self, *, model: str, api_key: str, max_tokens: int = 16000, timeout: float = 120.0):
        import anthropic

        self.model = model
        self.max_tokens = max_tokens
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=1)

    @staticmethod
    def _content(value):
        if isinstance(value, str):
            return value
        blocks = []
        for part in value:
            if part.get("type") == "text":
                blocks.append({"type": "text", "text": part["text"]})
            elif part.get("type") == "image_url":
                url = part["image_url"]["url"]
                if not url.startswith("data:"):
                    blocks.append({"type": "image", "source": {"type": "url", "url": url}})
                    continue
                header, data = url.split(",", 1)
                media_type = header[5:].split(";", 1)[0]
                base64.b64decode(data, validate=True)
                blocks.append({"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}})
            else:
                raise ValueError("unsupported message content block")
        return blocks

    def invoke(self, messages) -> ChatResponse:
        system_parts: list[str] = []
        converted = []
        for role, content in messages:
            if role == "system":
                system_parts.append(content if isinstance(content, str) else str(content))
                continue
            converted.append({"role": "assistant" if role in {"ai", "assistant"} else "user", "content": self._content(content)})
        request = {"model": self.model, "max_tokens": self.max_tokens, "messages": converted}
        if system_parts:
            request["system"] = "\n\n".join(system_parts)
        response = self._client.messages.create(**request)
        if response.stop_reason == "refusal":
            raise RuntimeError("model declined the request")
        text = "".join(block.text for block in response.content if block.type == "text")
        return ChatResponse(content=text)
