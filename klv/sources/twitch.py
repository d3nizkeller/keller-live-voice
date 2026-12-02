"""Источник Twitch: чат по IRC.

Читается анонимно (justinfan-ник) — регистрация, токен и приложение Twitch
не нужны. Поддержка тегов: имя пользователя, bits, подписки, рейды.
"""

from __future__ import annotations

import random
import re
import socket
import ssl
import time
from typing import Optional

from ..model import Event, CHAT, GIFT, FOLLOW, SUBSCRIBE, SHARE
from .base import Source, EventFn, StatusFn

HOST = "irc.chat.twitch.tv"
PORT = 6697
TAG_RE = re.compile(r"^@(\S+) ")


class TwitchSource(Source):
    name = "twitch"
    title = "Twitch"

    def __init__(self, channel: str, on_event: EventFn, on_status: Optional[StatusFn] = None) -> None:
        super().__init__(self.clean_channel(channel).lower(), on_event, on_status)
        self._sock: Optional[ssl.SSLSocket] = None

    def run(self) -> None:
        if not self.channel:
            self.on_status("error", "Не указан канал Twitch")
            return
        self.on_status("connecting", f"Подключаюсь к Twitch #{self.channel}…")
        nick = f"justinfan{random.randint(10000, 99999)}"
        try:
            raw = socket.create_connection((HOST, PORT), timeout=15)
            ctx = ssl.create_default_context()
            sock = ctx.wrap_socket(raw, server_hostname=HOST)
            sock.settimeout(1.0)
        except (OSError, ssl.SSLError) as exc:
            self.on_status("error", f"Twitch недоступен: {exc}")
            return
        self._sock = sock
        try:
            self._send("CAP REQ :twitch.tv/tags twitch.tv/commands")
            self._send("PASS SCHMOOPIIE")
            self._send(f"NICK {nick}")
            self._send(f"JOIN #{self.channel}")
            self.connected = True
            self.on_status("connected", f"Twitch #{self.channel} — чат подключён")
            self._loop(sock)
        finally:
            try:
                sock.close()
            except OSError:
                pass
            self._sock = None

    def _send(self, line: str) -> None:
        if self._sock is not None:
            self._sock.sendall((line + "\r\n").encode("utf-8"))

    def _loop(self, sock: ssl.SSLSocket) -> None:
        buffer = ""
        last_ping = time.time()
        while not self._stop.is_set():
            try:
                data = sock.recv(8192)
            except socket.timeout:
                if time.time() - last_ping > 240:
                    self.on_status("offline", "Twitch не отвечает")
                    break
                continue
            except (OSError, ssl.SSLError) as exc:
                self.on_status("error", f"Соединение разорвано: {exc}")
                break
            if not data:
                self.on_status("offline", "Twitch закрыл соединение")
                break
            buffer += data.decode("utf-8", "replace")
            while "\r\n" in buffer:
                line, buffer = buffer.split("\r\n", 1)
                if not line:
                    continue
                if line.startswith("PING"):
                    self._send("PONG " + line[5:])
                    last_ping = time.time()
                    continue
                self._handle(line)

    def _handle(self, line: str) -> None:
        tags = {}
        m = TAG_RE.match(line)
        if m:
            for pair in m.group(1).split(";"):
                if "=" in pair:
                    k, v = pair.split("=", 1)
                    tags[k] = v.replace("\\s", " ").replace("\\:", ";")
            line = line[m.end():]

        if " PRIVMSG " in line:
            head, _, text = line.partition(" :")
            user = tags.get("display-name") or head.split("!")[0].lstrip(":")
            bits = int(tags.get("bits") or 0)
            if bits:
                self.on_event(
                    Event(
                        kind=GIFT, platform="twitch", user=user,
                        user_id=tags.get("user-id", user), gift_name="Bits",
                        gift_count=bits, diamonds=bits, text=text,
                    )
                )
            self.on_event(
                Event(
                    kind=CHAT, platform="twitch", user=user,
                    user_id=tags.get("user-id", user), text=text,
                    extra={"mod": tags.get("mod") == "1", "subscriber": tags.get("subscriber") == "1"},
                )
            )
            return

        if " USERNOTICE " in line:
            _, _, text = line.partition(" :")
            user = tags.get("display-name") or tags.get("login") or "зритель"
            msg_id = tags.get("msg-id", "")
            kind = {
                "sub": SUBSCRIBE, "resub": SUBSCRIBE, "subgift": SUBSCRIBE,
                "anonsubgift": SUBSCRIBE, "raid": SHARE, "bitsbadgetier": GIFT,
            }.get(msg_id, FOLLOW)
            self.on_event(
                Event(
                    kind=kind, platform="twitch", user=user,
                    user_id=tags.get("user-id", user), text=text or tags.get("system-msg", ""),
                    gift_count=int(tags.get("msg-param-mass-gift-count") or 1),
                )
            )

    def shutdown(self) -> None:
        self._stop.set()
        sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass