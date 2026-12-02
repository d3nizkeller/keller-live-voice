"""Настройки, статистика и конвейер событий."""

import json
import tempfile
import unittest
from pathlib import Path

from klv.hub import Hub, Stats
from klv.model import Event, CHAT, GIFT, LIKE, FOLLOW
from klv.settings import DEFAULTS, Settings


class TestSettings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "settings.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaults(self):
        s = Settings(self.path)
        self.assertEqual(s.get("voice"), DEFAULTS["voice"])
        self.assertTrue(s.get("tts_enabled"))

    def test_roundtrip(self):
        s = Settings(self.path)
        s.set("channel", "teststreamer")
        s.set("rate", 15)
        again = Settings(self.path)
        self.assertEqual(again.get("channel"), "teststreamer")
        self.assertEqual(again.get("rate"), 15)

    def test_unknown_keys_ignored(self):
        self.path.write_text(json.dumps({"hacked": True, "voice": 123}), "utf-8")
        s = Settings(self.path)
        self.assertEqual(s.get("voice"), DEFAULTS["voice"])
        self.assertIsNone(s.get("hacked"))

    def test_reset(self):
        s = Settings(self.path)
        s.set("channel", "abc")
        s.reset()
        self.assertEqual(s.get("channel"), "")

    def test_no_paid_flags(self):
        """В программе не должно быть никаких признаков лицензирования."""
        for key in DEFAULTS:
            self.assertNotIn("license", key)
            self.assertNotIn("pro", key.split("_"))
            self.assertNotIn("trial", key)
            self.assertNotIn("subscription", key)


class TestStats(unittest.TestCase):
    def test_counters(self):
        st = Stats()
        st.apply(Event(kind=CHAT, user="a", text="hi"))
        st.apply(Event(kind=LIKE, user="b", likes=7))
        st.apply(Event(kind=GIFT, user="c", gift_name="Роза", gift_count=2, diamonds=20))
        st.apply(Event(kind=FOLLOW, user="d"))
        snap = st.snapshot()
        self.assertEqual(snap["messages"], 1)
        self.assertEqual(snap["likes"], 7)
        self.assertEqual(snap["gifts"], 2)
        self.assertEqual(snap["diamonds"], 20)
        self.assertEqual(snap["follows"], 1)

    def test_top_sorted(self):
        st = Stats()
        st.apply(Event(kind=LIKE, user="low", likes=3))
        st.apply(Event(kind=LIKE, user="high", likes=90))
        top = st.top("likes")
        self.assertEqual(top[0]["user"], "high")
        self.assertEqual(top[0]["value"], 90)


class TestHub(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = Settings(Path(self.tmp.name) / "s.json")
        self.settings.update({"tts_enabled": False, "overlay_enabled": False})
        self.hub = Hub(self.settings)
        self.seen = []
        self.hub.subscribe(lambda e, s: self.seen.append((e, s)))

    def tearDown(self):
        self.hub.shutdown()
        self.tmp.cleanup()

    def test_event_flows(self):
        self.hub.handle(Event(kind=CHAT, platform="demo", user="Dana", text="Привет"))
        self.assertEqual(len(self.seen), 1)
        self.assertEqual(self.hub.stats.messages, 1)

    def test_filter_blocks_command(self):
        self.settings.set("tts_enabled", True)
        self.hub.apply_settings()
        self.hub.handle(Event(kind=CHAT, platform="demo", user="Dana", text="!play"))
        self.assertIsNone(self.seen[0][1])
        self.assertEqual(self.hub.stats.skipped, 1)

    def test_speech_produced(self):
        self.settings.set("tts_enabled", True)
        self.hub.apply_settings()
        self.hub.tts.say = lambda *a, **k: None  # не синтезируем в тесте
        self.hub.handle(Event(kind=CHAT, platform="demo", user="Dana", text="Привет всем"))
        self.assertEqual(self.seen[0][1], "Dana пишет: Привет всем")

    def test_history_limit(self):
        self.settings.set("log_limit", 5)
        for i in range(20):
            self.hub.handle(Event(kind=CHAT, user=f"u{i}", text=f"сообщение {i}"))
        self.assertEqual(len(self.hub.history), 5)

    def test_demo_requires_no_channel(self):
        self.hub.connect("demo", "")
        self.assertIsNotNone(self.hub.source)
        self.hub.disconnect()

    def test_empty_channel_rejected(self):
        self.hub.connect("tiktok", "")
        self.assertIsNone(self.hub.source)
        self.assertEqual(self.hub.status, "error")


if __name__ == "__main__":
    unittest.main()