"""Реестр AI-провайдеров.

Использование:
    from providers import get_provider
    provider = get_provider()  # читает имя из config.AI_PROVIDER
    text = provider.chat(system, user, model="...")

Добавление нового провайдера:
    1. Создать класс-наследник BaseProvider в новом файле.
    2. Зарегистрировать его в `_REGISTRY` ниже под коротким именем.
    3. Опционально дописать дефолты base_url в DEFAULT_BASE_URLS.
"""

from typing import Dict, List, Type

import config

from .anthropic import AnthropicProvider
from .base import BaseProvider, ModelNotFoundError, ProviderError
from .gemini import GeminiProvider
from .ollama import OllamaProvider
from .openai import (
    LMStudioProvider,
    OpenAICompatibleProvider,
    OpenAIProvider,
    OpenRouterProvider,
)


_REGISTRY: Dict[str, Type[BaseProvider]] = {
    "ollama": OllamaProvider,
    "openai": OpenAIProvider,
    "anthropic": AnthropicProvider,
    "gemini": GeminiProvider,
    "openrouter": OpenRouterProvider,
    "lmstudio": LMStudioProvider,
    "openai_compatible": OpenAICompatibleProvider,
}


# Дефолтные эндпоинты — отображаются в GUI как hint и используются,
# если в настройках base_url пустой.
DEFAULT_BASE_URLS: Dict[str, str] = {
    "ollama": "http://localhost:11434",
    "openai": "https://api.openai.com",
    "anthropic": "https://api.anthropic.com",
    "gemini": "https://generativelanguage.googleapis.com",
    "openrouter": "https://openrouter.ai/api",
    "lmstudio": "http://localhost:1234",
    "openai_compatible": "",
}


# Дефолтные имена моделей — подставляются GUI при смене провайдера,
# чтобы пользователю не приходилось вспоминать "что у них там сейчас".
# (fast, quality)
DEFAULT_MODELS: Dict[str, Dict[str, str]] = {
    "ollama": {
        "fast": "qwen2.5:7b",
        "quality": "qwen2.5:14b",
    },
    "openai": {
        "fast": "gpt-4o-mini",
        "quality": "gpt-4o",
    },
    "anthropic": {
        "fast": "claude-3-5-haiku-latest",
        "quality": "claude-3-5-sonnet-latest",
    },
    "gemini": {
        "fast": "gemini-1.5-flash",
        "quality": "gemini-1.5-pro",
    },
    "openrouter": {
        "fast": "openai/gpt-4o-mini",
        "quality": "anthropic/claude-3.5-sonnet",
    },
    "lmstudio": {
        "fast": "local-model",
        "quality": "local-model",
    },
    "openai_compatible": {
        "fast": "",
        "quality": "",
    },
}


def list_providers() -> List[str]:
    return list(_REGISTRY.keys())


def get_provider(name: str = None) -> BaseProvider:
    """Создаёт экземпляр провайдера. По умолчанию читает config.AI_PROVIDER."""
    if name is None:
        name = getattr(config, "AI_PROVIDER", "ollama")
    name = (name or "ollama").lower()
    cls = _REGISTRY.get(name)
    if cls is None:
        raise ProviderError(
            f"Неизвестный провайдер '{name}'. Доступные: {list_providers()}"
        )
    base_url = (
        getattr(config, "AI_BASE_URL", "") or DEFAULT_BASE_URLS.get(name, "")
    )
    api_key = getattr(config, "AI_API_KEY", "") or ""
    timeout = int(getattr(config, "AI_TIMEOUT", 300))
    return cls(base_url=base_url, api_key=api_key, timeout=timeout)


__all__ = [
    "BaseProvider",
    "ProviderError",
    "ModelNotFoundError",
    "get_provider",
    "list_providers",
    "DEFAULT_BASE_URLS",
    "DEFAULT_MODELS",
]
