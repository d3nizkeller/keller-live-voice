"""Каталог бесплатных нейроголосов Microsoft Edge.

Ключи, регистрация и подписки не нужны: голоса берутся через edge-tts.
Список кешируется на диск, чтобы вкладка «Озвучка» открывалась мгновенно
и работала без интернета (синтез, конечно, интернет всё равно требует).
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, Dict, List

from .settings import config_dir

# Голоса, которые читают по-русски. Первые два — родные русские,
# остальные мультиязычные (русский текст произносят корректно).
RUSSIAN_VOICES: List[Dict[str, str]] = [
    {"id": "ru-RU-SvetlanaNeural", "name": "Светлана", "gender": "женский", "locale": "ru-RU"},
    {"id": "ru-RU-DmitryNeural", "name": "Дмитрий", "gender": "мужской", "locale": "ru-RU"},
    {"id": "en-US-AvaMultilingualNeural", "name": "Ава", "gender": "женский", "locale": "мульти"},
    {"id": "en-US-EmmaMultilingualNeural", "name": "Эмма", "gender": "женский", "locale": "мульти"},
    {"id": "fr-FR-VivienneMultilingualNeural", "name": "Вивьен", "gender": "женский", "locale": "мульти"},
    {"id": "en-US-AndrewMultilingualNeural", "name": "Эндрю", "gender": "мужской", "locale": "мульти"},
    {"id": "en-US-BrianMultilingualNeural", "name": "Брайан", "gender": "мужской", "locale": "мульти"},
    {"id": "en-AU-WilliamMultilingualNeural", "name": "Уильям", "gender": "мужской", "locale": "мульти"},
    {"id": "fr-FR-RemyMultilingualNeural", "name": "Реми", "gender": "мужской", "locale": "мульти"},
    {"id": "de-DE-FlorianMultilingualNeural", "name": "Флориан", "gender": "мужской", "locale": "мульти"},
    {"id": "de-DE-SeraphinaMultilingualNeural", "name": "Серафина", "gender": "женский", "locale": "мульти"},
    {"id": "it-IT-GiuseppeMultilingualNeural", "name": "Джузеппе", "gender": "мужской", "locale": "мульти"},
    {"id": "es-ES-TristanMultilingualNeural", "name": "Тристан", "gender": "мужской", "locale": "мульти"},
    {"id": "es-ES-XimenaMultilingualNeural", "name": "Химена", "gender": "женский", "locale": "мульти"},
    {"id": "ko-KR-SunHiNeural", "name": "Сун Хи", "gender": "женский", "locale": "ko-KR"},
    {"id": "zh-CN-XiaoxiaoNeural", "name": "Сяосяо", "gender": "женский", "locale": "zh-CN"},
]

CACHE_TTL = 7 * 24 * 3600


def _cache_path() -> Path:
    return config_dir() / "voices.json"


def load_cached() -> List[Dict[str, str]]:
    try:
        blob = json.loads(_cache_path().read_text("utf-8"))
        if isinstance(blob, dict) and isinstance(blob.get("voices"), list):
            return blob["voices"]
    except (OSError, ValueError):
        pass
    return []


def save_cached(voices: List[Dict[str, str]]) -> None:
    try:
        _cache_path().write_text(
            json.dumps({"ts": time.time(), "voices": voices}, ensure_ascii=False), "utf-8"
        )
    except OSError:
        pass


def cache_fresh() -> bool:
    try:
        blob = json.loads(_cache_path().read_text("utf-8"))
        return time.time() - float(blob.get("ts", 0)) < CACHE_TTL
    except (OSError, ValueError, TypeError):
        return False


async def fetch_all() -> List[Dict[str, str]]:
    """Тянет полный список голосов у Microsoft (318+ штук)."""
    import edge_tts

    raw: List[Dict[str, Any]] = await edge_tts.list_voices()
    out: List[Dict[str, str]] = []
    known = {v["id"]: v["name"] for v in RUSSIAN_VOICES}
    for v in raw:
        short = v.get("ShortName", "")
        if not short:
            continue
        out.append(
            {
                "id": short,
                "name": known.get(short, v.get("FriendlyName", short).split(" - ")[0]),
                "gender": "женский" if v.get("Gender") == "Female" else "мужской",
                "locale": v.get("Locale", ""),
            }
        )
    out.sort(key=lambda x: (not x["id"].startswith("ru"), x["locale"], x["name"]))
    return out


def get_voices(force: bool = False) -> List[Dict[str, str]]:
    """Список для интерфейса: кеш -> сеть -> встроенный минимум."""
    cached = load_cached()
    if cached and not force and cache_fresh():
        return cached
    try:
        fresh = asyncio.run(fetch_all())
        if fresh:
            save_cached(fresh)
            return fresh
    except Exception:
        pass
    return cached or list(RUSSIAN_VOICES)


def russian_first(voices: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Русские и мультиязычные наверх — их выбирают в 99% случаев."""
    def rank(v: Dict[str, str]) -> tuple:
        vid = v["id"]
        if vid.startswith("ru-"):
            return (0, vid)
        if "Multilingual" in vid:
            return (1, vid)
        return (2, v.get("locale", ""), vid)

    return sorted(voices, key=rank)


def display(v: Dict[str, str]) -> str:
    return f'{v["name"]} · {v["gender"]} · {v["id"]}'


def by_id(voices: List[Dict[str, str]], vid: str) -> Dict[str, str] | None:
    for v in voices:
        if v["id"] == vid:
            return v
    return None