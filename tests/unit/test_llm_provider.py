"""Tests for LLM provider abstraction — both RulesOnly and OllamaProvider.

Ollama tests use mock HTTP to avoid requiring a running Ollama instance.
"""

from __future__ import annotations

import pytest

from app.models.llm_provider import LLMProvider, OllamaProvider, RulesOnlyProvider


class TestRulesOnlyProvider:
    @pytest.mark.asyncio
    async def test_always_available(self):
        provider = RulesOnlyProvider()
        assert await provider.is_available() is True

    @pytest.mark.asyncio
    async def test_generate_returns_none(self):
        provider = RulesOnlyProvider()
        result = await provider.generate("any prompt", system="any system")
        assert result is None

    def test_model_name(self):
        provider = RulesOnlyProvider()
        assert provider.model_name == "rules-only"

    def test_is_llm_provider(self):
        provider = RulesOnlyProvider()
        assert isinstance(provider, LLMProvider)


class TestOllamaProvider:
    def test_default_model(self):
        provider = OllamaProvider()
        assert provider.model_name == "qwen2.5:latest"

    def test_custom_model(self):
        provider = OllamaProvider(model="llama2:7b")
        assert provider.model_name == "llama2:7b"

    def test_custom_base_url(self):
        provider = OllamaProvider(base_url="http://gpu-server:11434")
        assert provider._base_url == "http://gpu-server:11434"

    def test_is_llm_provider(self):
        provider = OllamaProvider()
        assert isinstance(provider, LLMProvider)

    @pytest.mark.asyncio
    async def test_unavailable_when_connection_refused(self):
        """When Ollama is not running, is_available should return False."""
        provider = OllamaProvider(base_url="http://localhost:99999")
        result = await provider.is_available()
        assert result is False

    @pytest.mark.asyncio
    async def test_generate_fails_gracefully(self):
        """When Ollama is not running, generate should return None."""
        provider = OllamaProvider(base_url="http://localhost:99999")
        result = await provider.generate("test prompt")
        assert result is None
