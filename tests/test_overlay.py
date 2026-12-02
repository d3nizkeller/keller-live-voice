"""Веб-сервер оверлея: маршруты, состояние, поток событий."""

import json
import tempfile
import unittest
import urllib.request
from pathlib import Path

from klv.hub import Hub
from klv.model import Event, CHAT
from klv.overlay import OverlayServer, WIDGETS
from klv.settings import Settings


class TestOverlay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.settings = Settings(Path(cls.tmp.name) / "s.json")
        cls.settings.update({"tts_enabled": False})
        cls.hub = Hub(cls.settings)
        cls.server = OverlayServer(cls.hub)
        cls.port = cls.server.start(port=0, lan=False)
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()
        cls.hub.shutdown()
        cls.tmp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=10) as r:
            return r.status, r.read().decode("utf-8")

    def test_started(self):
        self.assertGreater(self.port, 0)

    def test_index(self):
        code, body = self.get("/")
        self.assertEqual(code, 200)
        self.assertIn("Keller Live Voice", body)

    def test_all_widgets(self):
        for slug in WIDGETS:
            code, body = self.get("/" + slug)
            self.assertEqual(code, 200, slug)
            self.assertIn("<!doctype html>", body.lower())

    def test_static_assets(self):
        code, body = self.get("/klv.js")
        self.assertEqual(code, 200)
        self.assertIn("EventSource", body)
        code, body = self.get("/klv.css")
        self.assertEqual(code, 200)
        self.assertIn("--accent", body)

    def test_state_json(self):
        self.hub.handle(Event(kind=CHAT, platform="demo", user="Dana", text="Привет"))
        code, body = self.get("/state")
        data = json.loads(body)
        self.assertEqual(code, 200)
        self.assertGreaterEqual(data["stats"]["messages"], 1)
        self.assertIn("chat", data["widgets"])

    def test_health(self):
        code, body = self.get("/health")
        self.assertEqual(code, 200)
        self.assertTrue(json.loads(body)["ok"])

    def test_unknown_route(self):
        try:
            self.get("/nope")
            self.fail("ожидался 404")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 404)

    def test_no_external_resources(self):
        """Виджеты не должны тянуть ничего из интернета — OBS работает офлайн."""
        for slug in WIDGETS:
            _, body = self.get("/" + slug)
            self.assertNotIn("http://cdn", body)
            self.assertNotIn("https://cdn", body)
            self.assertNotIn("googleapis", body)


if __name__ == "__main__":
    unittest.main()