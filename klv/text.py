"""Очистка текста и фильтры озвучки.

Здесь нет ничего платформенного: на вход строка и настройки, на выход —
готовый к произнесению текст либо None (озвучивать не нужно).
"""

from __future__ import annotations

import re
import time
from collections import OrderedDict
from typing import Dict, Optional

# --- регулярные выражения -------------------------------------------------

URL_RE = re.compile(
    r"(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|net|org|ru|kz|tv|io|me|co|xyz|top|online|site|link|su|by|ua)\b\S*",
    re.IGNORECASE,
)
MENTION_RE = re.compile(r"@[\w.\-]+", re.UNICODE)
COMMAND_RE = re.compile(r"^\s*[!/.][\wа-яё]", re.IGNORECASE | re.UNICODE)

# Эмодзи и прочая пиктографика
EMOJI_RE = re.compile(
    "["
    "\U0001F000-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "\U00002190-\U000021FF"
    "\U00002B00-\U00002BFF"
    "\U0000FE00-\U0000FE0F"
    "\U0000200D"
    "\U000020E3"
    "\U00003030"
    "\U0000303D"
    "\U00002049"
    "\U0000203C"
    "]+",
    re.UNICODE,
)

CYRILLIC_RE = re.compile(r"[а-яёА-ЯЁ]")
LETTER_RE = re.compile(r"[a-zA-Zа-яА-ЯёЁ]")
REPEAT_CHAR_RE = re.compile(r"(.)\1{2,}", re.UNICODE)
SPACES_RE = re.compile(r"\s+")
KAOMOJI_RE = re.compile(r"[<>^]*[_\-oO0uUvVxX][._\-oO0uUvVxX][<>^]*")

# Небольшой словарь мата (RU + EN). Не претендует на полноту — дополняется
# пользователем в настройках «Свои запрещённые слова».
BAD_ROOTS = (
    "хуй", "хуе", "хуё", "пизд", "ебат", "ебан", "ебуч", "ёбан", "ебл",
    "бля", "сука", "суки", "сучк", "мудак", "мудил", "гандон", "гондон",
    "пидор", "пидар", "залуп", "дроч", "манда", "ебар", "уеб", "выёб",
    "fuck", "shit", "bitch", "cunt", "dick", "asshole", "bastard", "whore",
)


def contains_profanity(text: str, extra_words: str = "") -> bool:
    low = text.lower().replace("ё", "е")
    for root in BAD_ROOTS:
        if root.replace("ё", "е") in low:
            return True
    for word in _split_words(extra_words):
        if word and word in low:
            return True
    return False


def mask_profanity(text: str, extra_words: str = "", replacement: str = "цензура") -> str:
    """Заменяет матерные слова на нейтральное слово, чтобы синтез не спотыкался."""
    out = text
    for root in BAD_ROOTS:
        pat = re.compile(re.escape(root) + r"[а-яёa-z]*", re.IGNORECASE)
        out = pat.sub(replacement, out)
    for word in _split_words(extra_words):
        if word:
            out = re.compile(re.escape(word) + r"\w*", re.IGNORECASE).sub(replacement, out)
    return out


def _split_words(raw: str) -> list:
    return [w.strip().lower() for w in re.split(r"[,;\n]+", raw or "") if w.strip()]


def strip_emoji(text: str) -> str:
    return EMOJI_RE.sub(" ", text)


def strip_urls(text: str) -> str:
    return URL_RE.sub(" ", text)


def strip_mentions(text: str) -> str:
    return MENTION_RE.sub(" ", text)


def squeeze_repeats(text: str) -> str:
    """«привеееет» -> «привет», «ааааа» -> «а». Двойные буквы («класс») не трогает."""
    return REPEAT_CHAR_RE.sub(r"\1", text)


def normalize(text: str) -> str:
    return SPACES_RE.sub(" ", text).strip()


def is_command(text: str) -> bool:
    return bool(COMMAND_RE.match(text))


def has_letters(text: str) -> bool:
    return bool(LETTER_RE.search(text))


def clean(text: str, settings) -> str:
    """Приводит текст к произносимому виду согласно настройкам."""
    out = text or ""
    if settings.get("strip_urls", True):
        out = strip_urls(out)
    if settings.get("strip_mentions", True):
        out = strip_mentions(out)
    if settings.get("strip_emoji", True):
        out = strip_emoji(out)
    if settings.get("squeeze_repeats", True):
        out = squeeze_repeats(out)
    if settings.get("mask_profanity", True):
        out = mask_profanity(out, settings.get("extra_bad_words", ""))
    out = normalize(out)
    limit = int(settings.get("max_chars", 220) or 0)
    if limit and len(out) > limit:
        out = out[:limit].rstrip() + "…"
    return out


class DuplicateGuard:
    """Помнит последние N сообщений и гасит повторы в окне времени."""

    def __init__(self, window: float = 45.0, capacity: int = 300) -> None:
        self.window = window
        self.capacity = capacity
        self._seen: "OrderedDict[str, float]" = OrderedDict()

    def check(self, key: str, now: Optional[float] = None) -> bool:
        """True — сообщение новое, False — повтор."""
        now = now if now is not None else time.time()
        self._expire(now)
        norm = re.sub(r"\W+", "", key.lower())
        if not norm:
            return False
        if norm in self._seen:
            return False
        self._seen[norm] = now
        while len(self._seen) > self.capacity:
            self._seen.popitem(last=False)
        return True

    def _expire(self, now: float) -> None:
        stale = [k for k, t in self._seen.items() if now - t > self.window]
        for k in stale:
            self._seen.pop(k, None)

    def reset(self) -> None:
        self._seen.clear()


class TextFilter:
    """Полный конвейер: можно ли озвучивать событие и каким текстом."""

    def __init__(self, settings) -> None:
        self.settings = settings
        self.dupes = DuplicateGuard(window=float(settings.get("dupe_window", 45)))

    def update(self, settings) -> None:
        self.settings = settings
        self.dupes.window = float(settings.get("dupe_window", 45))

    def blocked_users(self) -> set:
        return {w.lower() for w in _split_words(self.settings.get("blocked_users", ""))}

    def process(self, event) -> Optional[str]:
        """Возвращает готовую фразу либо None, если озвучка не нужна."""
        s = self.settings
        kind = event.kind

        if not s.get("tts_enabled", True):
            return None
        if not s.get(f"speak_{kind}", kind == "chat"):
            return None

        user_key = (event.user or "").lower()
        if user_key and user_key in self.blocked_users():
            return None

        if kind == "chat":
            raw = event.text or ""
            if s.get("skip_commands", True) and is_command(raw):
                return None
            body = clean(raw, s)
            if not body or not has_letters(body):
                return None
            if len(body) < int(s.get("min_chars", 2) or 0):
                return None
            if s.get("only_cyrillic", False) and not CYRILLIC_RE.search(body):
                return None
            if s.get("skip_profanity", False) and contains_profanity(
                raw, s.get("extra_bad_words", "")
            ):
                return None
            if s.get("skip_duplicates", True):
                if not self.dupes.check(f"{user_key}|{body}"):
                    return None
            return self._render(kind, event, body)

        if kind == "gift":
            if int(event.gift_count or 1) < int(s.get("min_gift_count", 1) or 1):
                return None
            if int(event.diamonds or 0) < int(s.get("min_diamonds", 0) or 0):
                return None
            return self._render(kind, event, event.gift_name or "подарок")

        if kind == "like":
            if int(event.likes or 0) < int(s.get("min_likes", 10) or 0):
                return None
            if s.get("skip_duplicates", True):
                if not self.dupes.check(f"like|{user_key}", now=time.time()):
                    return None
            return self._render(kind, event, str(event.likes))

        return self._render(kind, event, event.text or "")

    def _render(self, kind: str, event, body: str) -> str:
        s = self.settings
        templates: Dict[str, str] = s.get("templates", {}) or {}
        default = {
            "chat": "{user} пишет: {text}",
            "gift": "{user} подарил {gift} {count} раз",
            "like": "{user} поставил {text} лайков",
            "follow": "Спасибо за подписку, {user}",
            "join": "{user} зашёл в эфир",
            "subscribe": "{user} оформил платную подписку",
            "share": "{user} поделился эфиром",
        }
        tpl = templates.get(kind) or default.get(kind, "{user} {text}")
        if kind == "chat" and not s.get("read_nickname", True):
            tpl = "{text}"
        values = {
            "user": event.user or "зритель",
            "text": body,
            "gift": event.gift_name or "",
            "count": event.gift_count or 1,
            "platform": event.platform,
            "diamonds": event.diamonds or 0,
        }
        try:
            out = tpl.format(**values)
        except (KeyError, IndexError, ValueError):
            out = f"{values['user']} {body}"
        return normalize(out)