"""Локальный веб-сервер оверлея для OBS и TikTok LIVE Studio.

Отдаёт готовые виджеты (чат, оповещения, топы, таймер) и поток событий SSE.
Никаких внешних CDN: весь CSS и JS встроены, поэтому виджет работает
даже без интернета — важно для OBS на слабом канале.
"""

from __future__ import annotations

import json
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Dict, List, Optional
from urllib.parse import urlparse

WEB_DIR = Path(__file__).parent / "web"

WIDGETS: Dict[str, str] = {
    "chat": "Чат",
    "alerts": "Оповещения (подарки, подписки)",
    "top-likes": "Топ лайков",
    "top-gifts": "Топ подарков",
    "gifts": "Лента подарков",
    "timer": "Таймер эфира и счётчики",
}


class OverlayServer:
    """HTTP + SSE. Подписывается на события Hub."""

    def __init__(self, hub, log: Optional[Callable[[str], None]] = None) -> None:
        self.hub = hub
        self.log = log or (lambda _m: None)
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._clients: List["queue.Queue[str]"] = []
        self._lock = threading.RLock()
        self.port = 0

    # --- жизненный цикл ---
    def start(self, port: Optional[int] = None, lan: Optional[bool] = None) -> int:
        if self.running:
            return self.port
        port = int(port if port is not None else self.hub.settings.get("overlay_port", 8765))
        lan = bool(lan if lan is not None else self.hub.settings.get("overlay_lan", False))
        host = "0.0.0.0" if lan else "127.0.0.1"
        handler = _make_handler(self)
        last_exc: Optional[Exception] = None
        for attempt_port in range(port, port + 10):
            try:
                self._httpd = ThreadingHTTPServer((host, attempt_port), handler)
                self.port = int(self._httpd.server_address[1])
                break
            except OSError as exc:
                last_exc = exc
        if self._httpd is None:
            self.log(f"Оверлей не запустился: {last_exc}")
            return 0
        self._httpd.daemon_threads = True
        self._thread = threading.Thread(target=self._httpd.serve_forever, name="klv-overlay", daemon=True)
        self._thread.start()
        self.hub.subscribe(self._on_event)
        self.hub.on_status(self._on_status)
        self.log(f"Оверлей запущен: {self.base_url}")
        return self.port

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None
        with self._lock:
            for q in self._clients:
                try:
                    q.put_nowait("__close__")
                except queue.Full:
                    pass
            self._clients.clear()
        self.port = 0

    @property
    def running(self) -> bool:
        return self._httpd is not None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}" if self.port else ""

    def url(self, widget: str) -> str:
        return f"{self.base_url}/{widget}" if self.port else ""

    # --- рассылка ---
    def broadcast(self, payload: dict) -> None:
        line = json.dumps(payload, ensure_ascii=False)
        with self._lock:
            clients = list(self._clients)
        for q in clients:
            try:
                q.put_nowait(line)
            except queue.Full:
                pass

    def _on_event(self, event, speech) -> None:
        self.broadcast({"type": "event", "event": event.to_dict(), "speech": speech,
                        "stats": self.hub.stats.snapshot()})

    def _on_status(self, state: str, text: str) -> None:
        self.broadcast({"type": "status", "state": state, "text": text,
                        "stats": self.hub.stats.snapshot()})

    def register(self) -> "queue.Queue[str]":
        q: "queue.Queue[str]" = queue.Queue(maxsize=200)
        with self._lock:
            self._clients.append(q)
        return q

    def unregister(self, q: "queue.Queue[str]") -> None:
        with self._lock:
            if q in self._clients:
                self._clients.remove(q)


def _make_handler(server: OverlayServer):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args):  # тишина в консоли
            pass

        # --- helpers ---
        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _html(self, name: str) -> None:
            path = WEB_DIR / f"{name}.html"
            if not path.is_file():
                self._send(404, b"not found", "text/plain; charset=utf-8")
                return
            self._send(200, path.read_bytes(), "text/html; charset=utf-8")

        # --- маршруты ---
        def do_GET(self):  # noqa: N802
            route = urlparse(self.path).path.strip("/")
            if route in ("", "index"):
                self._html("index")
            elif route in WIDGETS:
                self._html(route)
            elif route == "state":
                body = json.dumps(
                    {
                        "status": server.hub.status,
                        "status_text": server.hub.status_text,
                        "stats": server.hub.stats.snapshot(),
                        "history": [e.to_dict() for e in server.hub.history[-60:]],
                        "widgets": WIDGETS,
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
                self._send(200, body, "application/json; charset=utf-8")
            elif route == "events":
                self._sse()
            elif route == "health":
                self._send(200, b'{"ok":true}', "application/json")
            elif route in ("klv.js", "klv.css"):
                path = WEB_DIR / route
                ctype = ("application/javascript" if route.endswith(".js") else "text/css") + "; charset=utf-8"
                if path.is_file():
                    self._send(200, path.read_bytes(), ctype)
                else:
                    self._send(404, b"not found", "text/plain; charset=utf-8")
            else:
                self._send(404, b"not found", "text/plain; charset=utf-8")

        def _sse(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            q = server.register()
            try:
                hello = json.dumps(
                    {"type": "state", "stats": server.hub.stats.snapshot(),
                     "history": [e.to_dict() for e in server.hub.history[-30:]]},
                    ensure_ascii=False,
                )
                self.wfile.write(f"data: {hello}\n\n".encode("utf-8"))
                self.wfile.flush()
                while True:
                    try:
                        line = q.get(timeout=15)
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        continue
                    if line == "__close__":
                        break
                    self.wfile.write(f"data: {line}\n\n".encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                server.unregister(q)

    return Handler