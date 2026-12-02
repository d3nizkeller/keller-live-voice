"""Общий интерфейс источника событий."""

from __future__ import annotations

import threading
from typing import Callable, Optional

from ..model import Event

EventFn = Callable[[Event], None]
StatusFn = Callable[[str, str], None]  # (состояние, пояснение)


class Source:
    """Базовый класс: подключение к эфиру в отдельном потоке."""

    name = "base"
    title = "Источник"

    def __init__(self, channel: str, on_event: EventFn, on_status: Optional[StatusFn] = None) -> None:
        self.channel = channel
        self.on_event = on_event
        self.on_status = on_status or (lambda _s, _m: None)
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.connected = False

    # --- переопределяется в наследниках ---
    def run(self) -> None:  # pragma: no cover - абстрактно
        raise NotImplementedError

    # --- общее ---
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._safe_run, name=f"klv-{self.name}", daemon=True)
        self._thread.start()

    def _safe_run(self) -> None:
        try:
            self.run()
        except Exception as exc:
            self.connected = False
            self.on_status("error", str(exc))
        finally:
            self.connected = False

    def stop(self) -> None:
        self._stop.set()
        self.shutdown()
        self.connected = False

    def shutdown(self) -> None:
        """Освобождение ресурсов; вызывается при остановке."""

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    @staticmethod
    def clean_channel(raw: str) -> str:
        """@ник, ссылка или просто ник -> ник."""
        value = (raw or "").strip()
        if not value:
            return ""
        value = value.split("?")[0].rstrip("/")
        if "/" in value:
            value = value.rsplit("/", 1)[-1]
        return value.lstrip("@").strip()