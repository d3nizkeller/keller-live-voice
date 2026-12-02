"""Настройки приложения и их хранение на диске.

Файл настроек: %APPDATA%/KellerLiveVoice/settings.json на Windows,
~/.config/KellerLiveVoice/settings.json на других системах.
"""

from __future__ import annotations

import copy
import json
import os
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict

APP_NAME = "KellerLiveVoice"
APP_TITLE = "Keller Live Voice"
APP_VERSION = "1.0.0"

DEFAULTS: Dict[str, Any] = {
    # --- эфир ---
    "platform": "tiktok",
    "channel": "",
    "autoconnect": False,
    # --- озвучка ---
    "tts_enabled": True,
    "voice": "ru-RU-SvetlanaNeural",
    "voice_twitch": "ru-RU-DmitryNeural",
    "rate": 0,           # -50..50 (%)
    "volume": 0,         # -50..50 (%)
    "pitch": 0,          # -50..50 (Hz)
    "read_nickname": True,
    "queue_limit": 12,
    "user_voices": {},   # {"ник": "voice-short-name"}
    "kind_voices": {},   # {"gift": "voice-short-name"}
    "templates": {},
    # --- какие события озвучивать ---
    "speak_chat": True,
    "speak_gift": True,
    "speak_like": False,
    "speak_follow": True,
    "speak_join": False,
    "speak_subscribe": True,
    "speak_share": False,
    # --- фильтры ---
    "skip_commands": True,
    "strip_urls": True,
    "strip_mentions": True,
    "strip_emoji": True,
    "squeeze_repeats": True,
    "mask_profanity": True,
    "skip_profanity": False,
    "skip_duplicates": True,
    "dupe_window": 45,
    "only_cyrillic": False,
    "min_chars": 2,
    "max_chars": 220,
    "min_likes": 10,
    "min_gift_count": 1,
    "min_diamonds": 0,
    "extra_bad_words": "",
    "blocked_users": "",
    # --- оверлей / OBS ---
    "overlay_enabled": True,
    "overlay_port": 8765,
    "overlay_lan": False,
    "overlay_theme": "dark",
    "overlay_max_messages": 40,
    "overlay_font": 20,
    # --- журнал ---
    "log_limit": 500,
}


def config_dir() -> Path:
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or str(Path.home())
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


class Settings:
    """Словарь настроек с значениями по умолчанию и автосохранением."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (config_dir() / "settings.json")
        self._lock = threading.RLock()
        self._data: Dict[str, Any] = copy.deepcopy(DEFAULTS)
        self.load()

    # --- доступ ---
    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            if key in self._data:
                return self._data[key]
            return DEFAULTS.get(key, default)

    def set(self, key: str, value: Any, save: bool = True) -> None:
        with self._lock:
            self._data[key] = value
        if save:
            self.save()

    def update(self, values: Dict[str, Any], save: bool = True) -> None:
        with self._lock:
            self._data.update(values)
        if save:
            self.save()

    def as_dict(self) -> Dict[str, Any]:
        with self._lock:
            merged = copy.deepcopy(DEFAULTS)
            merged.update(self._data)
            return merged

    def reset(self) -> None:
        with self._lock:
            self._data = copy.deepcopy(DEFAULTS)
        self.save()

    # --- диск ---
    def load(self) -> None:
        try:
            raw = json.loads(Path(self.path).read_text("utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(raw, dict):
            with self._lock:
                for k, v in raw.items():
                    if k in DEFAULTS and isinstance(v, type(DEFAULTS[k])):
                        self._data[k] = v
                    elif k in DEFAULTS and isinstance(DEFAULTS[k], (int, float)) and isinstance(v, (int, float)):
                        self._data[k] = v

    def save(self) -> None:
        """Атомарная запись: сначала во временный файл, потом замена."""
        with self._lock:
            data = json.dumps(self._data, ensure_ascii=False, indent=2)
            target = Path(self.path)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=str(target.parent), suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(data)
            os.replace(tmp, target)
        except OSError:
            pass