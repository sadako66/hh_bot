"""Google Gemini через generativelanguage.googleapis.com.

Особенности:
  - модель попадает прямо в URL: /v1beta/models/<model>:generateContent;
  - api_key передаётся как query-параметр ?key=<key>;
  - system message — отдельное поле systemInstruction;
  - формат ответа: candidates[].content.parts[].text.
"""

import requests

from .base import BaseProvider, ModelNotFoundError, ProviderError


class GeminiProvider(BaseProvider):
    name = "gemini"
    default_base_url = "https://generativelanguage.googleapis.com"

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
                "gemini: не указан API key. Заполни поле в Settings."
            )

        url = (
            f"{self._effective_base_url()}/v1beta/models/{model}"
            f":generateContent"
        )
        try:
            r = requests.post(
                url,
                params={"key": self.api_key},
                json={
                    "systemInstruction": {"parts": [{"text": system}]},
                    "contents": [
                        {"role": "user", "parts": [{"text": user}]}
                    ],
                    "generationConfig": {"temperature": temperature},
                },
                timeout=self.timeout,
            )
        except requests.exceptions.ConnectionError as e:
            raise ProviderError(
                f"gemini: не удалось подключиться к {url}"
            ) from e
        except requests.exceptions.Timeout as e:
            raise ProviderError(f"gemini: таймаут {self.timeout}c") from e

        if r.status_code in (401, 403):
            raise ProviderError(
                f"{r.status_code}: проблема с API key. "
                f"Проверь ключ в console.cloud.google.com."
            )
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
            status = (
                err.get("status", "") if isinstance(err, dict) else ""
            ).upper()
            if status == "NOT_FOUND" or "not found" in msg.lower():
                raise ModelNotFoundError(f"{model}: {msg}")
            raise ProviderError(msg)

        candidates = data.get("candidates") or []
        if not candidates:
            raise ProviderError(f"пустой ответ: {data}")
        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts).strip()
        if not text:
            raise ProviderError(f"пустой content: {data}")
        return text
