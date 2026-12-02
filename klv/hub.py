"""Центральный узел: источники -> статистика -> фильтры -> озвучка и оверлей."""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from typing import Callable, Dict, List, Optional

from .model import Event, CHAT, GIFT, LIKE, FOLLOW, JOIN, SUBSCRIBE
from .sources.base import Source
from .sources.demo import DemoSource
from .sources.tiktok import TikTokSource
from .sources.twitch import TwitchSource
from .text import TextFilter
from .tts import TtsEngine

SOURCES = {"tiktok": TikTokSource, "twitch": TwitchSource, "demo": DemoSource}


class Stats:
    """Счётчики эфира и топы зрителей."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.started = time.time()
        self.messages = 0
        self.likes = 0
        self.gifts = 0
        self.diamonds = 0
        self.follows = 0
        self.subscribes = 0
        self.joins = 0
        self.viewers = 0
        self.likes_by: Dict[str, int] = defaultdict(int)
        self.gifts_by: Dict[str, int] = defaultdict(int)
        self.spoken = 0
        self.skipped = 0

    def apply(self, event: Event) -> None:
        if event.kind == CHAT:
            self.messages += 1
        elif event.kind == LIKE:
            self.likes += event.likes or 1
            self.likes_by[event.user] += event.likes or 1
            if event.total_likes:
                self.likes = max(self.likes, event.total_likes)
        elif event.kind == GIFT:
            self.gifts += event.gift_count or 1
            self.diamonds += event.diamonds or 0
            self.gifts_by[event.user] += event.diamonds or event.gift_count or 1
        elif event.kind == FOLLOW:
            self.follows += 1
        elif event.kind == SUBSCRIBE:
            self.subscribes += 1
        elif event.kind == JOIN:
            self.joins += 1
        if event.viewers:
            self.viewers = event.viewers

    def top(self, kind: str, limit: int = 10) -> List[dict]:
        table = self.likes_by if kind == "likes" else self.gifts_by
        rows = sorted(table.items(), key=lambda kv: kv[1], reverse=True)[:limit]
        return [{"user": u, "value": v} for u, v in rows]

    def snapshot(self) -> dict:
        return {
            "uptime": int(time.time() - self.started),
            "messages": self.messages,
            "likes": self.likes,
            "gifts": self.gifts,
            "diamonds": self.diamonds,
            "follows": self.follows,
            "subscribes": self.subscribes,
            "viewers": self.viewers,
            "spoken": self.spoken,
            "skipped": self.skipped,
            "top_likes": self.top("likes"),
            "top_gifts": self.top("gifts"),
        }


class Hub:
    """Склеивает всё вместе. Один экземпляр на приложение."""

    def __init__(self, settings, log: Optional[Callable[[str], None]] = None) -> None:
        self.settings = settings
        self.log = log or (lambda _m: None)
        self.stats = Stats()
        self.filter = TextFilter(settings)
        self.tts = TtsEngine(settings, self.log)
        self.source: Optional[Source] = None
        self.status = "offline"
        self.status_text = "Не подключено"
        self.history: List[Event] = []
        self._lock = threading.RLock()
        self._listeners: List[Callable[[Event, Optional[str]], None]] = []
        self._status_listeners: List[Callable[[str, str], None]] = []
        self.tts.start()

    # --- подписки ---
    def subscribe(self, fn: Callable[[Event, Optional[str]], None]) -> None:
        with self._lock:
            self._listeners.append(fn)

    def on_status(self, fn: Callable[[str, str], None]) -> None:
        with self._lock:
            self._status_listeners.append(fn)

    def _emit(self, event: Event, speech: Optional[str]) -> None:
        with self._lock:
            listeners = list(self._listeners)
        for fn in listeners:
            try:
                fn(event, speech)
            except Exception as exc:
                self.log(f"Слушатель события упал: {exc}")

    def _set_status(self, state: str, text: str) -> None:
        self.status, self.status_text = state, text
        self.log(text)
        with self._lock:
            listeners = list(self._status_listeners)
        for fn in listeners:
            try:
                fn(state, text)
            except Exception:
                pass

    # --- подключение ---
    def connect(self, platform: Optional[str] = None, channel: Optional[str] = None) -> None:
        self.disconnect()
        platform = platform or self.settings.get("platform", "tiktok")
        channel = channel if channel is not None else self.settings.get("channel", "")
        cls = SOURCES.get(platform)
        if cls is None:
            self._set_status("error", f"Неизвестная платформа: {platform}")
            return
        if platform != "demo" and not Source.clean_channel(channel):
            self._set_status("error", "Введите ник стримера")
            return
        self.stats.reset()
        self.filter.dupes.reset()
        self.settings.update({"platform": platform, "channel": channel})
        self.source = cls(channel, self.handle, self._set_status)
        self.source.start()

    def disconnect(self) -> None:
        if self.source is not None:
            try:
                self.source.stop()
            except Exception:
                pass
            self.source = None
        self.tts.clear()
        if self.status != "offline":
            self._set_status("offline", "Отключено")

    @property
    def connected(self) -> bool:
        return bool(self.source and self.source.connected)

    # --- конвейер ---
    def handle(self, event: Event) -> None:
        self.stats.apply(event)
        speech = None
        try:
            speech = self.filter.process(event)
        except Exception as exc:
            self.log(f"Фильтр: {exc}")
        if speech:
            self.stats.spoken += 1
            self.tts.say(speech, voice=self.tts.pick_voice(event))
        else:
            self.stats.skipped += 1
        with self._lock:
            self.history.append(event)
            limit = int(self.settings.get("log_limit", 500))
            if len(self.history) > limit:
                del self.history[: len(self.history) - limit]
        self._emit(event, speech)

    def apply_settings(self) -> None:
        self.filter.update(self.settings)

    def test_voice(self, voice: Optional[str] = None) -> None:
        self.tts.test_voice(voice or self.settings.get("voice"))

    def shutdown(self) -> None:
        self.disconnect()
        self.tts.stop()