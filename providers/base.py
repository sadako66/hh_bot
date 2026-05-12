"""Базовый класс AI-провайдера и общие исключения."""

from abc import ABC, abstractmethod


class ProviderError(RuntimeError):
    """Любая ошибка провайдера: сеть, авторизация, неверный формат и т.п."""


class ModelNotFoundError(ProviderError):
    """Запрошенная модель не найдена / не доступна. Используется для
    fallback-логики в `ai.py` (с QUALITY на FAST)."""


class BaseProvider(ABC):
    """Минимальный интерфейс. Любой LLM сводится к одному вызову chat()."""

    name: str = "base"

    def __init__(
        self,
        base_url: str = "",
        api_key: str = "",
        timeout: int = 300,
    ) -> None:
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key or ""
        self.timeout = timeout

    @abstractmethod
    def chat(
        self,
        system: str,
        user: str,
        model: str,
        temperature: float = 0.3,
    ) -> str:
        """Один блокирующий вызов LLM. Возвращает текст ответа.

        Должен бросать ModelNotFoundError если модель не найдена,
        и ProviderError для остальных проблем.
        """

    def test_connection(self, model: str = "") -> str:
        """Короткий health-check. Должен вернуть содержательную строку
        вроде 'OK: <model>' или бросить ProviderError. По дефолту
        делает минимальный chat-запрос; провайдеры могут переопределить
        более лёгким методом (list models)."""
        if not model:
            raise ProviderError(
                "Укажите модель (fast или quality) для проверки соединения."
            )
        text = self.chat(
            system="Reply with the single word OK and nothing else.",
            user="ping",
            model=model,
            temperature=0,
        )
        return f"OK ({self.name} / {model}): {text.strip()[:80]}"
