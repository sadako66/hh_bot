"""OpenAI и OpenAI-compatible провайдеры (OpenRouter, LM Studio, custom).

Все они используют один и тот же протокол /v1/chat/completions,
поэтому логика одна — отличаются только дефолтные base_url и
требование к API-ключу.
"""

from typing import Optional

import requests

from .base import BaseProvider, ModelNotFoundError, ProviderError


class OpenAIProvider(BaseProvider):
    """Сам OpenAI и любой совместимый по /v1/chat/completions сервис."""

    name = "openai"
    default_base_url = "https://api.openai.com"
    requires_api_key = True

    def _effective_base_url(self) -> str:
        return self.base_url or self.default_base_url

    def chat(
        self,
        system: str,
        user: str,
        model: str,
        temperature: float = 0.3,
    ) -> str:
        if self.requires_api_key and not self.api_key:
            raise ProviderError(
                f"{self.name}: не указан API key. Заполни поле в Settings."
            )

        url = f"{self._effective_base_url()}/v1/chat/completions"
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            r = requests.post(
                url,
                headers=headers,
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "temperature": temperature,
                    "stream": False,
                },
                timeout=self.timeout,
            )
        except requests.exceptions.ConnectionError as e:
            raise ProviderError(
                f"{self.name}: не удалось подключиться к {url}"
            ) from e
        except requests.exceptions.Timeout as e:
            raise ProviderError(
                f"{self.name}: таймаут {self.timeout}c"
            ) from e

        return self._parse_response(r, model)

    @staticmethod
    def _parse_response(r: requests.Response, model: str) -> str:
        if r.status_code == 401:
            raise ProviderError(f"401 Unauthorized — проверь API key")
        if r.status_code == 404:
            raise ModelNotFoundError(
                f"404: модель '{model}' не найдена / не доступна"
            )
        if r.status_code == 429:
            raise ProviderError(f"429 Rate limit: {r.text[:200]}")
        if r.status_code != 200:
            body = r.text[:300]
            if "model" in body.lower() and "not found" in body.lower():
                raise ModelNotFoundError(f"{model}: {body}")
            raise ProviderError(f"HTTP {r.status_code}: {body}")

        try:
            data = r.json()
        except ValueError as e:
            raise ProviderError(f"некорректный JSON: {r.text[:200]}") from e

        if "error" in data:
            err = data["error"]
            msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
            if "model" in msg.lower() and (
                "not found" in msg.lower() or "does not exist" in msg.lower()
            ):
                raise ModelNotFoundError(f"{model}: {msg}")
            raise ProviderError(msg)

        choices = data.get("choices") or []
        if not choices:
            raise ProviderError(f"пустой ответ: {data}")
        text = choices[0].get("message", {}).get("content")
        if not text:
            raise ProviderError(f"пустой content: {data}")
        return text

    def test_connection(self, model: str = "") -> str:
        """Используем /v1/models — лёгкий health-check без затрат токенов."""
        if self.requires_api_key and not self.api_key:
            raise ProviderError("API key не указан")

        url = f"{self._effective_base_url()}/v1/models"
        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            r = requests.get(
                url, headers=headers, timeout=min(15, self.timeout)
            )
        except requests.exceptions.ConnectionError as e:
            raise ProviderError(f"не удалось подключиться к {url}") from e

        if r.status_code == 401:
            raise ProviderError("401 Unauthorized — проверь API key")
        if r.status_code == 404:
            # некоторые OpenAI-compat не имеют /v1/models — fallback на chat
            return super().test_connection(model)
        if r.status_code != 200:
            raise ProviderError(f"HTTP {r.status_code}: {r.text[:200]}")

        try:
            data = r.json()
            models = [m.get("id", "") for m in data.get("data", [])]
        except (ValueError, AttributeError):
            return f"OK ({self.name})"

        info = (
            f"OK ({self.name} @ {self._effective_base_url()}). "
            f"Доступно моделей: {len(models)}"
        )
        if model and models and model not in models:
            info += f"\n[!] модель '{model}' не найдена в списке."
        elif model:
            info += f". '{model}' доступна."
        return info


class OpenRouterProvider(OpenAIProvider):
    name = "openrouter"
    default_base_url = "https://openrouter.ai/api"
    requires_api_key = True


class LMStudioProvider(OpenAIProvider):
    """LM Studio запускает локальный OpenAI-совместимый сервер,
    обычно на 1234 порту, без авторизации."""

    name = "lmstudio"
    default_base_url = "http://localhost:1234"
    requires_api_key = False


class OpenAICompatibleProvider(OpenAIProvider):
    """Произвольный OpenAI-совместимый endpoint. Пользователь сам
    указывает base_url; api_key опциональный."""

    name = "openai_compatible"
    default_base_url = ""
    requires_api_key = False
