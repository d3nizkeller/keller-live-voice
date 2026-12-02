"""Демо-эфир: генератор событий для проверки без реального стрима.

Нужен, чтобы настроить голоса, фильтры и оверлей заранее — и чтобы
программу можно было протестировать, даже если никто сейчас не в эфире.
"""

from __future__ import annotations

import random
import time

from ..model import Event, CHAT, GIFT, LIKE, FOLLOW, JOIN
from .base import Source

NAMES = [
    "Aidos", "Marina_KZ", "Dana", "Timur", "Alina", "Ержан", "Камила",
    "Nurlan", "Vika", "Данияр", "Sasha", "Милана", "Arman", "Ольга",
]
PHRASES = [
    "Привет из Алматы!",
    "Первый раз на эфире, очень нравится",
    "Какой сегодня план на стрим?",
    "Светлана читает мой комментарий, ура",
    "Звук отличный, картинка чёткая",
    "А можно музыку потише?",
    "привееееет всем в чате",
    "Сколько уже идёт эфир?",
    "Ставлю лайки, продолжай",
    "Передай привет Караганде",
    "!команда которую не надо озвучивать",
    "смотри https://example.com/ссылка",
    "@Aidos привет, ты тут?",
    "🔥🔥🔥 классный стрим 🔥",
    "Что за игра? Подскажи название",
    "Спасибо за вчерашний эфир, было круто",
]
GIFTS = [("Роза", 1), ("TikTok", 1), ("Панда", 5), ("Сердечко", 10), ("Ракета", 1000)]


class DemoSource(Source):
    name = "demo"
    title = "Демо-эфир"

    def run(self) -> None:
        self.connected = True
        self.on_status("connected", "Демо-эфир запущен (события вымышленные)")
        rng = random.Random(20260202)
        total = 0
        while not self._stop.is_set():
            roll = rng.random()
            who = rng.choice(NAMES)
            if roll < 0.62:
                evt = Event(kind=CHAT, platform="demo", user=who, user_id=who.lower(),
                            text=rng.choice(PHRASES))
            elif roll < 0.78:
                count = rng.randint(1, 12)
                total += count
                evt = Event(kind=LIKE, platform="demo", user=who, user_id=who.lower(),
                            likes=count, total_likes=total)
            elif roll < 0.90:
                name, price = rng.choice(GIFTS)
                count = rng.randint(1, 5)
                evt = Event(kind=GIFT, platform="demo", user=who, user_id=who.lower(),
                            gift_name=name, gift_count=count, diamonds=price * count)
            elif roll < 0.96:
                evt = Event(kind=FOLLOW, platform="demo", user=who, user_id=who.lower())
            else:
                evt = Event(kind=JOIN, platform="demo", user=who, user_id=who.lower())
            self.on_event(evt)
            # пауза с джиттером, чтобы очередь озвучки вела себя как в жизни
            for _ in range(int(rng.uniform(12, 40))):
                if self._stop.is_set():
                    break
                time.sleep(0.1)
        self.on_status("offline", "Демо-эфир остановлен")