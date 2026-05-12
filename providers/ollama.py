"""Локальный Ollama (/api/chat). Не требует API-ключа."""

import requests

from .base import BaseProvider, ModelNotFoundError, ProviderError


class OllamaProvider(BaseProvider):
    name = "ollama"

    def chat(
        self,
        system: str,
        user: str,
        model: str,
        temperature: float = 0.3,
    ) -> str:
        url = f"{self.base_url}/api/chat"
        try:
            r = requests.post(
                url,
                json={
                    "model": model,
                    "stream": False,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "options": {"temperature": temperature},
                },
                timeout=self.timeout,
            )
        except requests.exceptions.ConnectionError as e:
            raise ProviderError(
                f"не удалось подключиться к {self.base_url}. "
                f"Запусти `ollama serve`."
            ) from e
        except requests.exceptions.Timeout as e:
            raise ProviderError(f"таймаут {self.timeout}c") from e

        if r.status_code != 200:
            body = r.text[:300]
            if "not found" in body.lower():
                raise ModelNotFoundError(f"{model}: {body}")
            raise ProviderError(f"HTTP {r.status_code} ({model}): {body}")

        data = r.json()
        if "error" in data:
            err = str(data["error"])
            if "not found" in err.lower() or "no such" in err.lower():
                raise ModelNotFoundError(f"{model}: {err}")
            raise ProviderError(f"{model}: {err}")

        msg = data.get("message", {})
        text = msg.get("content")
        if not text:
            raise ProviderError(f"{model}: пустой ответ: {data}")
        return text

    def test_connection(self, model: str = "") -> str:
        """Используем /api/tags — это самый дешёвый health-check
        (просто список моделей, без загрузки в RAM)."""
        try:
            r = requests.get(
                f"{self.base_url}/api/tags",
                timeout=min(15, self.timeout),
            )
        except requests.exceptions.ConnectionError as e:
            raise ProviderError(
                f"не удалось подключиться к {self.base_url}"
            ) from e
        if r.status_code != 200:
            raise ProviderError(f"HTTP {r.status_code}: {r.text[:200]}")
        models = [m.get("name", "") for m in r.json().get("models", [])]
        info = f"OK (ollama @ {self.base_url}). Доступно моделей: {len(models)}"
        if model and models and model not in models:
            info += (
                f"\n[!] модель '{model}' не скачана. "
                f"`ollama pull {model}` чтобы добавить."
            )
        elif model:
            info += f". '{model}' доступна."
        return info
