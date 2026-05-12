"""Anthropic Claude через /v1/messages.

У Claude отдельный формат:
  - system передаётся как top-level поле, а не в messages;
  - max_tokens обязателен;
  - заголовок anthropic-version обязателен.
"""

import requests

from .base import BaseProvider, ModelNotFoundError, ProviderError


ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_MAX_TOKENS = 1500


class AnthropicProvider(BaseProvider):
    name = "anthropic"
    default_base_url = "https://api.anthropic.com"

    def _effective_base_url(self) -> str:
        return self.base_url or self.default_base_url

    def chat(
        self,
        system: str,
        user: str,
        model: str,
        temperature: float = 0.3,
    ) -> str:
        if not self.api_key:
            raise ProviderError(
                "anthropic: не указан API key. Заполни поле в Settings."
            )

        url = f"{self._effective_base_url()}/v1/messages"
        try:
            r = requests.post(
                url,
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": ANTHROPIC_VERSION,
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "max_tokens": DEFAULT_MAX_TOKENS,
                    "temperature": temperature,
                    "system": system,
                    "messages": [{"role": "user", "content": user}],
                },
                timeout=self.timeout,
            )
        except requests.exceptions.ConnectionError as e:
            raise ProviderError(
                f"anthropic: не удалось подключиться к {url}"
            ) from e
        except requests.exceptions.Timeout as e:
            raise ProviderError(f"anthropic: таймаут {self.timeout}c") from e

        if r.status_code == 401:
            raise ProviderError("401 Unauthorized — проверь API key")
        if r.status_code == 404:
            raise ModelNotFoundError(f"404: модель '{model}' не найдена")
        if r.status_code == 429:
            raise ProviderError(f"429 Rate limit: {r.text[:200]}")
        if r.status_code != 200:
            body = r.text[:300]
            if "model" in body.lower() and "not" in body.lower():
                raise ModelNotFoundError(f"{model}: {body}")
            raise ProviderError(f"HTTP {r.status_code}: {body}")

        try:
            data = r.json()
        except ValueError as e:
            raise ProviderError(f"некорректный JSON: {r.text[:200]}") from e

        if "error" in data:
            err = data["error"]
            msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
            err_type = (
                err.get("type", "") if isinstance(err, dict) else ""
            ).lower()
            if "not_found" in err_type or "model" in msg.lower() and "not" in msg.lower():
                raise ModelNotFoundError(f"{model}: {msg}")
            raise ProviderError(msg)

        blocks = data.get("content") or []
        text_parts = [
            b.get("text", "") for b in blocks if b.get("type") == "text"
        ]
        text = "".join(text_parts).strip()
        if not text:
            raise ProviderError(f"пустой content: {data}")
        return text
