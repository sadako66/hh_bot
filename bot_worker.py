"""Qt-обёртка для запуска бота из GUI без блокировки UI-потока.

BotWorker (QThread) внутри своего потока зовёт `auto_apply.run_session`.
Все события из бэкенда (логи, статусы, счётчики) приходят сюда через
объект QtObserver и пробрасываются дальше как Qt-сигналы.

Останов: GUI вызывает `worker.request_stop()` — внутри это просто
`threading.Event.set()`. Бэкенд проверяет флаг между вакансиями и
во время «человеческих» пауз, поэтому остановка происходит мягко
(не дольше длительности текущего шага).
"""

import threading
from typing import Any, Dict

from PySide6.QtCore import QObject, QThread, Signal

from auto_apply import BotObserver, StopFlag, run_session


class _ThreadingStopFlag(StopFlag):
    """Адаптер: даёт `auto_apply` штатный StopFlag-интерфейс,
    а внутри использует threading.Event."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def is_set(self) -> bool:
        return self._event.is_set()

    def set(self) -> None:
        self._event.set()


class _QtObserver(QObject, BotObserver):
    """Прокидывает вызовы бэкенда в Qt-сигналы. Сигналы безопасно
    пересекают границу потоков (QueuedConnection по умолчанию)."""

    log_signal = Signal(str, str)  # level, msg
    status_signal = Signal(str)
    stats_signal = Signal(dict)

    def __init__(self) -> None:
        QObject.__init__(self)

    def log(self, level: str, msg: str) -> None:
        self.log_signal.emit(level, msg)

    def set_status(self, text: str) -> None:
        self.status_signal.emit(text)

    def set_stats(self, **kwargs) -> None:
        self.stats_signal.emit(dict(kwargs))


class BotWorker(QThread):
    """Запускает один прогон бота в отдельном потоке."""

    log = Signal(str, str)
    status = Signal(str)
    stats = Signal(dict)
    finished_with_result = Signal(dict)
    finished_with_error = Signal(str)

    def __init__(self, parent: QObject = None) -> None:
        super().__init__(parent)
        self._stop = _ThreadingStopFlag()
        self._observer = _QtObserver()

        # Прокидываем сигналы внутреннего observer наружу.
        self._observer.log_signal.connect(self.log)
        self._observer.status_signal.connect(self.status)
        self._observer.stats_signal.connect(self.stats)

    def request_stop(self) -> None:
        self._stop.set()

    def run(self) -> None:  # noqa: D401 — Qt overrides
        try:
            result: Dict[str, Any] = run_session(
                observer=self._observer,
                stop=self._stop,
            )
            self.finished_with_result.emit(result)
        except Exception as e:
            self.finished_with_error.emit(str(e))
