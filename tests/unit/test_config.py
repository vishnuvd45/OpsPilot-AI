"""Tests for centralized configuration."""

import os
import pytest
from app.config import AppConfig, get_config, reset_config, StorageConfig, LLMConfig


class TestAppConfig:
    """Tests for AppConfig defaults."""

    def test_default_values(self):
        config = AppConfig()
        assert config.version == "0.6.0"
        assert config.api.port == 8000
        assert config.api.debug is False
        assert config.llm.provider == "ollama"
        assert config.llm.model == "qwen2.5:7b"
        assert config.correlation.time_window_minutes == 60

    def test_storage_paths(self):
        storage = StorageConfig()
        assert str(storage.history_path).endswith("history.json")
        assert str(storage.feedback_path).endswith("feedback.json")

    def test_storage_ensure_dirs(self, tmp_path):
        storage = StorageConfig(base_dir=tmp_path / "subdir")
        storage.ensure_dirs()
        assert (tmp_path / "subdir").exists()


class TestGetConfig:
    """Tests for config singleton."""

    def setup_method(self):
        reset_config()

    def teardown_method(self):
        reset_config()

    def test_singleton(self):
        c1 = get_config()
        c2 = get_config()
        assert c1 is c2

    def test_reset(self):
        c1 = get_config()
        reset_config()
        c2 = get_config()
        assert c1 is not c2


class TestLLMConfig:
    """Tests for LLM configuration."""

    def test_defaults(self):
        config = LLMConfig()
        assert config.timeout_seconds == 30
        assert config.max_retries == 2
        assert "11434" in config.base_url
