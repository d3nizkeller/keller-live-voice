"""Озвучка: синтез через бесплатные Edge-голоса и воспроизведение.

Синтез — edge-tts (без ключей и регистрации).
Воспроизведение на Windows — системный MCI через ctypes, никаких сторонних
плееров и DLL ставить не нужно. На macOS/Linux используются afplay/ffplay/
mpg123, если они есть в системе.
"""

from __future__ import annotations

import asyncio
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Optional

LogFn = Callable[[str], None]


def _pct(value: int) -> str:
    value = max(-50, min(50, int(value)))
    return f"{value:+d}%"


def _hz(value: int) -> str:
    value = max(-50, min(50, int(value)))
    return f"{value:+d}Hz"


async def synthesize(text: str, voice: str, rate: int = 0, volume: int = 0, pitch: int = 0) -> bytes:
    """Возвращает mp3-байты. Бросает исключение при сетевой ошибке."""
    import edge_tts

    communicate = edge_tts.Communicate(
        text, voice, rate=_pct(rate), volume=_pct(volume), pitch=_hz(pitch)
    )
    chunks = bytearray()
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio":
            chunks.extend(chunk["data"])
    if not chunks:
        raise RuntimeError("синтез вернул пустой звук")
    return bytes(chunks)


# --- воспроизведение ------------------------------------------------------


class _WindowsMci:
    """Проигрывание mp3 штатным механизмом Windows (winmm.dll)."""

    def __init__(self) -> None:
        import ctypes

        self.winmm = ctypes.windll.winmm  # type: ignore[attr-defined]
        self._n = 0
        self._lock = threading.Lock()

    def _send(self, command: str) -> int:
        import ctypes

        buf = ctypes.create_unicode_buffer(255)
        return self.winmm.mciSendStringW(command, buf, 254, 0)

    def play(self, path: str, timeout: float = 60.0) -> None:
        with self._lock:
            self._n += 1
            alias = f"klv{self._n}"
        short = str(Path(path))
        if self._send(f'open "{short}" type mpegvideo alias {alias}') != 0:
            # запасной вариант: тип устройства определяет сама система
            if self._send(f'open "{short}" alias {alias}') != 0:
                return
        try:
            self._send(f"play {alias}")
            deadline = time.time() + timeout
            import ctypes

            buf = ctypes.create_unicode_buffer(255)
            while time.time() < deadline:
                self.winmm.mciSendStringW(f"status {alias} mode", buf, 254, 0)
                if buf.value != "playing":
                    break
                time.sleep(0.05)
        finally:
            self._send(f"close {alias}")


class Player:
    """Кроссплатформенный проигрыватель коротких mp3."""

    def __init__(self, log: Optional[LogFn] = None) -> None:
        self.log = log or (lambda _m: None)
        self._mci = None
        self._backend = "none"
        if sys.platform.startswith("win"):
            try:
                self._mci = _WindowsMci()
                self._backend = "mci"
            except Exception as exc:  # pragma: no cover - только на Windows
                self.log(f"MCI недоступен: {exc}")
        if self._backend == "none":
            for cmd, args in (
                ("afplay", []),
                ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet"]),
                ("mpg123", ["-q"]),
                ("cvlc", ["--play-and-exit", "--quiet"]),
            ):
                if shutil.which(cmd):
                    self._backend = cmd
                    self._args = args
                    break

    @property
    def backend(self) -> str:
        return self._backend

    def play(self, path: str) -> None:
        if self._backend == "mci" and self._mci is not None:
            self._mci.play(path)
            return
        if self._backend == "none":
            return
        cmd = [self._backend] + getattr(self, "_args", []) + [path]
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90)
        except (OSError, subprocess.SubprocessError) as exc:
            self.log(f"Плеер {self._backend}: {exc}")


# --- очередь озвучки ------------------------------------------------------


class TtsEngine:
    """Фоновый поток: синтез и последовательное проигрывание очереди."""

    def __init__(self, settings, log: Optional[LogFn] = None) -> None:
        self.settings = settings
        self.log = log or (lambda _m: None)
        self.player = Player(self.log)
        self._q: "queue.Queue[Optional[dict]]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._tmp = Path(tempfile.mkdtemp(prefix="klv-tts-"))
        self.spoken = 0
        self.failed = 0
        self.last_error = ""

    # --- жизненный цикл ---
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._worker, name="klv-tts", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.clear()
        self._q.put(None)
        if self._thread:
            self._thread.join(timeout=3)
        shutil.rmtree(self._tmp, ignore_errors=True)

    def clear(self) -> None:
        try:
            while True:
                self._q.get_nowait()
        except queue.Empty:
            pass

    @property
    def pending(self) -> int:
        return self._q.qsize()

    # --- постановка ---
    def say(self, text: str, voice: Optional[str] = None, priority: bool = False) -> None:
        if not text:
            return
        limit = int(self.settings.get("queue_limit", 12) or 0)
        if limit and self._q.qsize() >= limit:
            # не копим отставание от эфира: выбрасываем самое старое
            try:
                self._q.get_nowait()
            except queue.Empty:
                pass
        item = {"text": text, "voice": voice or self.settings.get("voice")}
        if priority:
            self.clear()
        self._q.put(item)

    def test_voice(self, voice: str, text: str = "Привет! Так я читаю ваш чат.") -> None:
        self.say(text, voice=voice, priority=True)

    # --- рабочий поток ---
    def _worker(self) -> None:
        while not self._stop.is_set():
            try:
                item = self._q.get(timeout=0.3)
            except queue.Empty:
                continue
            if item is None:
                break
            try:
                self._speak(item)
            except Exception as exc:
                self.failed += 1
                self.last_error = str(exc)
                self.log(f"Озвучка не удалась: {exc}")

    def _speak(self, item: dict) -> None:
        s = self.settings
        data = asyncio.run(
            synthesize(
                item["text"],
                item["voice"],
                rate=int(s.get("rate", 0)),
                volume=int(s.get("volume", 0)),
                pitch=int(s.get("pitch", 0)),
            )
        )
        path = self._tmp / f"{time.time_ns()}.mp3"
        path.write_bytes(data)
        try:
            self.player.play(str(path))
            self.spoken += 1
        finally:
            try:
                path.unlink()
            except OSError:
                pass

    def pick_voice(self, event) -> str:
        """Личный голос зрителя -> голос типа события -> голос платформы."""
        s = self.settings
        user_voices = s.get("user_voices", {}) or {}
        for key in (event.user, (event.user or "").lower()):
            if key and key in user_voices:
                return user_voices[key]
        kind_voices = s.get("kind_voices", {}) or {}
        if event.kind in kind_voices:
            return kind_voices[event.kind]
        if event.platform == "twitch":
            return s.get("voice_twitch") or s.get("voice")
        return s.get("voice")