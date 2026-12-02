"""Проверка очистки текста и фильтров озвучки."""

import unittest

from klv.model import Event, CHAT, GIFT, LIKE
from klv.settings import DEFAULTS
from klv.text import (
    DuplicateGuard,
    TextFilter,
    clean,
    contains_profanity,
    is_command,
    mask_profanity,
    squeeze_repeats,
    strip_emoji,
    strip_mentions,
    strip_urls,
)


def cfg(**kw):
    data = dict(DEFAULTS)
    data.update(kw)
    return data


class TestCleaning(unittest.TestCase):
    def test_urls(self):
        self.assertNotIn("example", strip_urls("смотри https://example.com/abc тут"))
        self.assertNotIn("сайт", strip_urls("заходи на сайт.kz быстро"))

    def test_mentions(self):
        self.assertEqual(strip_mentions("@Aidos привет").strip(), "привет")

    def test_emoji(self):
        self.assertEqual(strip_emoji("привет 🔥🔥 всем").split(), ["привет", "всем"])

    def test_repeats(self):
        self.assertEqual(squeeze_repeats("привеееет"), "привет")

    def test_commands(self):
        self.assertTrue(is_command("!song"))
        self.assertTrue(is_command("/play"))
        self.assertFalse(is_command("привет!"))

    def test_profanity(self):
        self.assertTrue(contains_profanity("ну ты и мудак"))
        self.assertFalse(contains_profanity("отличный стрим"))
        self.assertNotIn("мудак", mask_profanity("ну ты и мудак"))

    def test_extra_words(self):
        self.assertTrue(contains_profanity("спойлер фильма", "спойлер"))

    def test_clean_pipeline(self):
        out = clean("@Aidos привеееет 🔥 https://a.com/xxx", cfg())
        self.assertEqual(out, "привет")

    def test_max_chars(self):
        out = clean("а" * 500, cfg(max_chars=50, squeeze_repeats=False))
        self.assertLessEqual(len(out), 51)


class TestDuplicateGuard(unittest.TestCase):
    def test_repeat_blocked(self):
        g = DuplicateGuard(window=60)
        self.assertTrue(g.check("привет", now=100))
        self.assertFalse(g.check("привет", now=110))

    def test_window_expires(self):
        g = DuplicateGuard(window=10)
        self.assertTrue(g.check("привет", now=100))
        self.assertTrue(g.check("привет", now=200))

    def test_punctuation_ignored(self):
        g = DuplicateGuard()
        self.assertTrue(g.check("привет!!!", now=100))
        self.assertFalse(g.check("ПРИВЕТ", now=101))


class TestTextFilter(unittest.TestCase):
    def test_chat_ok(self):
        f = TextFilter(cfg())
        out = f.process(Event(kind=CHAT, user="Aidos", text="Привет из Алматы"))
        self.assertEqual(out, "Aidos пишет: Привет из Алматы")

    def test_nickname_off(self):
        f = TextFilter(cfg(read_nickname=False))
        self.assertEqual(f.process(Event(kind=CHAT, user="Aidos", text="Привет")), "Привет")

    def test_command_skipped(self):
        f = TextFilter(cfg())
        self.assertIsNone(f.process(Event(kind=CHAT, user="A", text="!song")))

    def test_tts_disabled(self):
        f = TextFilter(cfg(tts_enabled=False))
        self.assertIsNone(f.process(Event(kind=CHAT, user="A", text="привет")))

    def test_kind_disabled(self):
        f = TextFilter(cfg(speak_gift=False))
        self.assertIsNone(f.process(Event(kind=GIFT, user="A", gift_name="Роза")))

    def test_blocked_user(self):
        f = TextFilter(cfg(blocked_users="бот, spamer"))
        self.assertIsNone(f.process(Event(kind=CHAT, user="Бот", text="привет")))

    def test_only_cyrillic(self):
        f = TextFilter(cfg(only_cyrillic=True))
        self.assertIsNone(f.process(Event(kind=CHAT, user="A", text="hello stream")))
        self.assertIsNotNone(f.process(Event(kind=CHAT, user="B", text="привет стрим")))

    def test_min_likes(self):
        f = TextFilter(cfg(speak_like=True, min_likes=10))
        self.assertIsNone(f.process(Event(kind=LIKE, user="A", likes=3)))
        self.assertIsNotNone(f.process(Event(kind=LIKE, user="B", likes=50)))

    def test_gift_threshold(self):
        f = TextFilter(cfg(min_diamonds=100))
        self.assertIsNone(f.process(Event(kind=GIFT, user="A", gift_name="Роза", diamonds=1)))
        self.assertIsNotNone(f.process(Event(kind=GIFT, user="B", gift_name="Ракета", diamonds=1000)))

    def test_custom_template(self):
        f = TextFilter(cfg(templates={"chat": "{text} — говорит {user}"}))
        self.assertEqual(f.process(Event(kind=CHAT, user="Dana", text="Йоу")), "Йоу — говорит Dana")

    def test_bad_template_fallback(self):
        f = TextFilter(cfg(templates={"chat": "{unknown_key}"}))
        self.assertIn("привет", f.process(Event(kind=CHAT, user="Dana", text="привет")))

    def test_duplicates_skipped(self):
        f = TextFilter(cfg())
        self.assertIsNotNone(f.process(Event(kind=CHAT, user="A", text="одинаково")))
        self.assertIsNone(f.process(Event(kind=CHAT, user="A", text="одинаково")))


if __name__ == "__main__":
    unittest.main()