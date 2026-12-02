"""Единая модель события эфира.

Любой источник (TikTok, Twitch, демо) приводит свои данные к этому формату,
дальше конвейер работает одинаково для всех платформ.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Any, Dict

# Типы событий
CHAT = "chat"
GIFT = "gift"
LIKE = "like"
FOLLOW = "follow"
JOIN = "join"
SUBSCRIBE = "subscribe"
SHARE = "share"

ALL_KINDS = (CHAT, GIFT, LIKE, FOLLOW, JOIN, SUBSCRIBE, SHARE)

KIND_TITLES: Dict[str, str] = {
    CHAT: "Сообщение",
    GIFT: "Подарок",
    LIKE: "Лайки",
    FOLLOW: "Подписка",
    JOIN: "Заход в эфир",
    SUBSCRIBE: "Платная подписка",
    SHARE: "Репост",
}


@dataclass
class Event:
    """Одно событие эфира — сообщение, подарок, лайк и т. д."""

    kind: str = CHAT
    platform: str = "demo"
    user: str = ""
    user_id: str = ""
    text: str = ""
    avatar: str = ""
    gift_name: str = ""
    gift_count: int = 0
    diamonds: int = 0
    likes: int = 0
    total_likes: int = 0
    viewers: int = 0
    ts: float = field(default_factory=time.time)
    eid: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @property
    def label(self) -> str:
        """Короткая строка для журнала."""
        who = self.user or "зритель"
        if self.kind == CHAT:
            return f"{who}: {self.text}"
        if self.kind == GIFT:
            n = f" x{self.gift_count}" if self.gift_count > 1 else ""
            return f"{who} подарил «{self.gift_name}»{n}"
        if self.kind == LIKE:
            return f"{who} поставил {self.likes} лайк(ов)"
        if self.kind == FOLLOW:
            return f"{who} подписался"
        if self.kind == JOIN:
            return f"{who} зашёл в эфир"
        if self.kind == SUBSCRIBE:
            return f"{who} оформил платную подписку"
        if self.kind == SHARE:
            return f"{who} поделился эфиром"
        return f"{who}: {self.text}"


def make(kind: str, platform: str, user: str, **kw: Any) -> Event:
    """Быстрый конструктор события."""
    return Event(kind=kind, platform=platform, user=user, **kw)