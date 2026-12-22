"""Centralized configuration management for OpsPilot AI.

All settings are loaded from environment variables with sensible defaults.
No secrets are hardcoded. Configuration is validated at startup.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class StorageConfig:
    """File-backed storage configuration."""

    base_dir: Path = field(default_factory=lambda: Path(os.getenv("OPSPILOT_DATA_DIR", "data")))
    history_file: str = "history.json"
    feedback_file: str = "feedback.json"
    correlation_file: str = "correlations.json"
    alert_file: str = "alerts.json"

    @property
    def history_path(self) -> Path:
        return self.base_dir / self.history_file

    @property
    def feedback_path(self) -> Path:
        return self.base_dir / self.feedback_file

    @property
    def correlation_path(self) -> Path:
        return self.base_dir / self.correlation_file

    @property
    def alert_path(self) -> Path:
        return self.base_dir / self.alert_file

    def ensure_dirs(self) -> None:
        """Create storage directories if they don't exist."""
        self.base_dir.mkdir(parents=True, exist_ok=True)


@dataclass(frozen=True)
class LLMConfig:
    """LLM provider configuration."""

    provider: str = field(default_factory=lambda: os.getenv("OPSPILOT_LLM_PROVIDER", "ollama"))
    model: str = field(default_factory=lambda: os.getenv("OPSPILOT_LLM_MODEL", "qwen2.5:7b"))
    base_url: str = field(default_factory=lambda: os.getenv("OPSPILOT_LLM_URL", "http://localhost:11434"))
    timeout_seconds: int = field(default_factory=lambda: int(os.getenv("OPSPILOT_LLM_TIMEOUT", "30")))
    max_retries: int = field(default_factory=lambda: int(os.getenv("OPSPILOT_LLM_RETRIES", "2")))


@dataclass(frozen=True)
class APIConfig:
    """FastAPI server configuration."""

    host: str = field(default_factory=lambda: os.getenv("OPSPILOT_API_HOST", "0.0.0.0"))
    port: int = field(default_factory=lambda: int(os.getenv("OPSPILOT_API_PORT", "8000")))
    debug: bool = field(default_factory=lambda: os.getenv("OPSPILOT_DEBUG", "false").lower() == "true")
    log_level: str = field(default_factory=lambda: os.getenv("OPSPILOT_LOG_LEVEL", "INFO"))


@dataclass(frozen=True)
class CorrelationConfig:
    """Correlation engine tuning."""

    time_window_minutes: int = field(
        default_factory=lambda: int(os.getenv("OPSPILOT_CORR_TIME_WINDOW", "60"))
    )
    similarity_threshold: float = field(
        default_factory=lambda: float(os.getenv("OPSPILOT_CORR_THRESHOLD", "0.3"))
    )
    cluster_threshold: float = field(
        default_factory=lambda: float(os.getenv("OPSPILOT_CORR_CLUSTER_THRESHOLD", "0.25"))
    )


@dataclass(frozen=True)
class AlertConfig:
    """Alert service tuning."""

    suppression_window_minutes: int = field(
        default_factory=lambda: int(os.getenv("OPSPILOT_ALERT_SUPPRESS_WINDOW", "30"))
    )
    flap_window_minutes: int = field(
        default_factory=lambda: int(os.getenv("OPSPILOT_ALERT_FLAP_WINDOW", "60"))
    )


@dataclass(frozen=True)
class AppConfig:
    """Root configuration container."""

    storage: StorageConfig = field(default_factory=StorageConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    api: APIConfig = field(default_factory=APIConfig)
    correlation: CorrelationConfig = field(default_factory=CorrelationConfig)
    alert: AlertConfig = field(default_factory=AlertConfig)
    version: str = "0.6.0"


# Singleton
_config: AppConfig | None = None


def get_config() -> AppConfig:
    """Get or create the application configuration."""
    global _config
    if _config is None:
        _config = AppConfig()
    return _config


def reset_config() -> None:
    """Reset config (for testing)."""
    global _config
    _config = None
