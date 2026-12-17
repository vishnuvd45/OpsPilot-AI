"""Model provider abstraction for local and future LLM integrations.

Keeps model-specific code separate from business logic.
Defaults to rules-only mode when no model is available.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Optional

logger = logging.getLogger(__name__)


class LLMProvider(ABC):
    """Abstract base for LLM providers."""

    @abstractmethod
    async def generate(self, prompt: str, system: str = "") -> Optional[str]:
        """Generate a completion. Returns None on failure."""
        ...

    @abstractmethod
    async def is_available(self) -> bool:
        """Check if the model is ready."""
        ...

    @property
    @abstractmethod
    def model_name(self) -> str:
        ...


class OllamaProvider(LLMProvider):
    """Ollama local model provider."""

    def __init__(self, model: str = "qwen2.5:latest", base_url: str = "http://localhost:11434"):
        self._model = model
        self._base_url = base_url

    @property
    def model_name(self) -> str:
        return self._model

    async def is_available(self) -> bool:
        try:
            import httpx

            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{self._base_url}/api/tags")
                if resp.status_code == 200:
                    models = resp.json().get("models", [])
                    return any(m.get("name", "").startswith(self._model.split(":")[0]) for m in models)
            return False
        except Exception:
            return False

    async def generate(self, prompt: str, system: str = "") -> Optional[str]:
        try:
            import httpx

            payload = {
                "model": self._model,
                "prompt": prompt,
                "system": system,
                "stream": False,
                "options": {"temperature": 0.1, "num_predict": 1024},
            }
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(f"{self._base_url}/api/generate", json=payload)
                if resp.status_code == 200:
                    return resp.json().get("response", "").strip()
            return None
        except Exception as e:
            logger.warning("Ollama generation failed: %s", e)
            return None


class RulesOnlyProvider(LLMProvider):
    """Fallback provider that returns None, forcing rules-only mode."""

    @property
    def model_name(self) -> str:
        return "rules-only"

    async def is_available(self) -> bool:
        return True

    async def generate(self, prompt: str, system: str = "") -> Optional[str]:
        return None
