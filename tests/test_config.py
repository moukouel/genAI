"""Tests for core/config.py — Claude primary, Ollama fallback"""

from core.config import (
    get_llm_model,
    get_llm_provider,
    get_env,
    is_anthropic_available,
    PRIMARY_MODEL,
    FALLBACK_MODEL,
)


class TestGetLlmModel:
    def test_explicit_override_wins(self, monkeypatch):
        monkeypatch.setenv("BEEAI_LLM_MODEL", "openai:gpt-4o")
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        assert get_llm_model() == "openai:gpt-4o"

    def test_claude_when_api_key_set(self, monkeypatch):
        monkeypatch.delenv("BEEAI_LLM_MODEL", raising=False)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        assert get_llm_model() == PRIMARY_MODEL
        assert "anthropic:" in get_llm_model()

    def test_ollama_fallback_when_no_key(self, monkeypatch):
        monkeypatch.delenv("BEEAI_LLM_MODEL", raising=False)
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        assert get_llm_model() == FALLBACK_MODEL
        assert "ollama:" in get_llm_model()

    def test_explicit_ollama_override(self, monkeypatch):
        monkeypatch.setenv("BEEAI_LLM_MODEL", "ollama:llama3.3")
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        # Explicit override wins even if Claude is available
        assert get_llm_model() == "ollama:llama3.3"

    def test_explicit_claude_model_choice(self, monkeypatch):
        monkeypatch.setenv("BEEAI_LLM_MODEL", "anthropic:claude-opus-4")
        assert get_llm_model() == "anthropic:claude-opus-4"


class TestIsAnthropicAvailable:
    def test_available_with_key(self, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        assert is_anthropic_available() is True

    def test_unavailable_without_key(self, monkeypatch):
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        assert is_anthropic_available() is False

    def test_empty_key_is_unavailable(self, monkeypatch):
        monkeypatch.setenv("ANTHROPIC_API_KEY", "")
        assert is_anthropic_available() is False


class TestGetLlmProvider:
    def test_anthropic_provider(self, monkeypatch):
        monkeypatch.delenv("BEEAI_LLM_MODEL", raising=False)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        assert get_llm_provider() == "Anthropic Claude"

    def test_ollama_provider(self, monkeypatch):
        monkeypatch.delenv("BEEAI_LLM_MODEL", raising=False)
        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        assert get_llm_provider() == "Ollama (local)"

    def test_openai_provider(self, monkeypatch):
        monkeypatch.setenv("BEEAI_LLM_MODEL", "openai:gpt-4o")
        assert get_llm_provider() == "OpenAI"

    def test_watsonx_provider(self, monkeypatch):
        monkeypatch.setenv("BEEAI_LLM_MODEL", "watsonx:ibm/granite-3-8b-instruct")
        assert get_llm_provider() == "IBM watsonx"


class TestGetEnv:
    def test_returns_value(self, monkeypatch):
        monkeypatch.setenv("MY_TEST_KEY", "hello")
        assert get_env("MY_TEST_KEY") == "hello"

    def test_returns_default(self, monkeypatch):
        monkeypatch.delenv("MY_TEST_KEY", raising=False)
        assert get_env("MY_TEST_KEY", "fallback") == "fallback"

    def test_returns_empty_default(self, monkeypatch):
        monkeypatch.delenv("MY_TEST_KEY", raising=False)
        assert get_env("MY_TEST_KEY") == ""
