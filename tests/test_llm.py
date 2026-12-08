"""Provider selection without network calls or real credentials."""
import base64

import pytest

from safeguide import llm

KEYS = ["LLM_PROVIDER", "LLM_MODEL", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GMS_KEY", "GMS_BASE_URL", "EMBEDDING_PROVIDER"]
GMS_URL = "https://gms.example.invalid/v1/"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in KEYS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_auto_selects_first_configured_key(clean_env):
    assert llm.chat_provider() == "gms" and not llm.has_chat_key()
    clean_env.setenv("GMS_KEY", "placeholder-gms")
    clean_env.setenv("GMS_BASE_URL", GMS_URL)
    assert llm.chat_provider() == "gms" and llm.has_chat_key()
    clean_env.setenv("ANTHROPIC_API_KEY", "placeholder-anthropic")
    assert llm.chat_provider() == "anthropic"
    clean_env.setenv("OPENAI_API_KEY", "placeholder-openai")
    assert llm.chat_provider() == "openai"


def test_explicit_provider_and_aliases(clean_env):
    clean_env.setenv("OPENAI_API_KEY", "placeholder-openai")
    clean_env.setenv("LLM_PROVIDER", "claude")
    assert llm.chat_provider() == "anthropic"
    assert not llm.has_chat_key() and llm.chat_key_name() == "ANTHROPIC_API_KEY"
    clean_env.setenv("LLM_PROVIDER", "unknown")
    with pytest.raises(ValueError):
        llm.chat_provider()


def test_openai_and_gms_models_use_their_base_urls(clean_env):
    clean_env.setenv("OPENAI_API_KEY", "placeholder-openai")
    model = llm.chat_model()
    assert "api.openai.com" in str(model.openai_api_base) and "gms" not in str(model.openai_api_base)
    clean_env.setenv("LLM_PROVIDER", "gms")
    clean_env.setenv("GMS_KEY", "placeholder-gms")
    clean_env.setenv("GMS_BASE_URL", GMS_URL)
    clean_env.setenv("LLM_MODEL", "gpt-custom")
    model = llm.chat_model()
    assert str(model.openai_api_base).rstrip("/") == GMS_URL.rstrip("/") and model.model_name == "gpt-custom"


def test_gms_address_is_configuration_not_code(clean_env):
    import inspect

    assert "gms." not in inspect.getsource(llm)
    clean_env.setenv("LLM_PROVIDER", "gms")
    clean_env.setenv("GMS_KEY", "placeholder-gms")
    assert not llm.has_chat_key() and llm.chat_key_name() == "GMS_BASE_URL"
    with pytest.raises(ValueError, match="GMS_BASE_URL"):
        llm.chat_model()
    clean_env.setenv("GMS_BASE_URL", "http://insecure.example.invalid/v1")
    assert not llm.has_chat_key()
    clean_env.setenv("GMS_BASE_URL", "https://gms.example.invalid/v1")
    assert llm.has_chat_key() and llm.embedding_endpoint()[0] == GMS_URL + "embeddings"


def test_embeddings_never_use_anthropic(clean_env):
    clean_env.setenv("ANTHROPIC_API_KEY", "placeholder-anthropic")
    with pytest.raises(ValueError):
        llm.embedding_endpoint()
    clean_env.setenv("GMS_KEY", "placeholder-gms")
    clean_env.setenv("GMS_BASE_URL", GMS_URL)
    assert llm.embedding_endpoint()[0] == GMS_URL + "embeddings"
    clean_env.setenv("OPENAI_API_KEY", "placeholder-openai")
    assert llm.embedding_endpoint()[0] == "https://api.openai.com/v1/embeddings"


def test_claude_adapter_converts_messages(clean_env):
    pytest.importorskip("anthropic")
    clean_env.setenv("ANTHROPIC_API_KEY", "placeholder-anthropic")
    model = llm.chat_model()
    assert isinstance(model, llm.ClaudeChat) and model.model == "claude-opus-5-5"
    sent = {}

    class Block:
        def __init__(self, kind, text=""):
            self.type, self.text = kind, text

    class Response:
        stop_reason = "end_turn"
        content = [Block("thinking"), Block("text", '{"ok":'), Block("text", "true}")]

    class Messages:
        def create(self, **kwargs):
            sent.update(kwargs)
            return Response()

    model._client = type("Client", (), {"messages": Messages()})()
    image = "data:image/png;base64," + base64.b64encode(b"png").decode()
    result = model.invoke([
        ("system", "rules"),
        ("human", [{"type": "text", "text": "read"}, {"type": "image_url", "image_url": {"url": image}}]),
    ])
    assert result.content == '{"ok":true}'
    assert sent["system"] == "rules"
    blocks = sent["messages"][0]["content"]
    assert sent["messages"][0]["role"] == "user"
    assert blocks[1]["source"]["media_type"] == "image/png"
