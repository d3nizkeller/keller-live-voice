"""Точка входа Keller Live Voice.

Запуск с интерфейсом:      python run.py
Запуск без окна (сервер):  python run.py --headless --platform demo
Список голосов:            python run.py --list-voices
"""

from __future__ import annotations

import argparse
import signal
import sys
import time


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="KellerLiveVoice",
        description="Бесплатная озвучка чата TikTok/Twitch и виджеты для OBS. Без подписок.",
    )
    p.add_argument("--headless", action="store_true", help="без окна, только консоль и оверлей")
    p.add_argument("--platform", choices=["tiktok", "twitch", "demo"], help="платформа эфира")
    p.add_argument("--channel", help="ник стримера")
    p.add_argument("--voice", help="голос, например ru-RU-SvetlanaNeural")
    p.add_argument("--port", type=int, help="порт оверлея (по умолчанию 8765)")
    p.add_argument("--lan", action="store_true", help="разрешить доступ к оверлею с других устройств")
    p.add_argument("--no-tts", action="store_true", help="не озвучивать, только лента и виджеты")
    p.add_argument("--duration", type=int, default=0, help="сколько секунд работать в headless (0 — бесконечно)")
    p.add_argument("--list-voices", action="store_true", help="показать доступные голоса и выйти")
    p.add_argument("--version", action="store_true", help="версия программы")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)

    from klv.settings import APP_TITLE, APP_VERSION, Settings

    if args.version:
        print(f"{APP_TITLE} {APP_VERSION}")
        return 0

    if args.list_voices:
        from klv.voices import get_voices, russian_first

        for v in russian_first(get_voices()):
            print(f'{v["id"]:42} {v["name"]:14} {v["gender"]}')
        return 0

    settings = Settings()
    overrides = {}
    if args.platform:
        overrides["platform"] = args.platform
    if args.channel:
        overrides["channel"] = args.channel
    if args.voice:
        overrides["voice"] = args.voice
    if args.port:
        overrides["overlay_port"] = args.port
    if args.lan:
        overrides["overlay_lan"] = True
    if args.no_tts:
        overrides["tts_enabled"] = False
    if overrides:
        settings.update(overrides)

    if args.headless:
        return run_headless(settings, args)

    try:
        from klv.gui import App
    except ImportError as exc:
        print(f"Графический интерфейс недоступен ({exc}).")
        print("Запустите без окна: python run.py --headless --platform demo")
        return run_headless(settings, args)

    App(settings).mainloop()
    return 0


def run_headless(settings, args) -> int:
    from klv.hub import Hub
    from klv.overlay import OverlayServer

    hub = Hub(settings, log=lambda m: print(f"[klv] {m}", flush=True))
    hub.subscribe(lambda e, speech: print(f"  {e.label}" + ("  🔊" if speech else ""), flush=True))

    overlay = OverlayServer(hub, log=lambda m: print(f"[klv] {m}", flush=True))
    port = overlay.start()
    if port:
        print(f"[klv] Виджеты для OBS: {overlay.base_url}/", flush=True)

    hub.connect(settings.get("platform"), settings.get("channel"))

    stop = {"flag": False}

    def _sig(*_a):
        stop["flag"] = True

    for sig_name in ("SIGINT", "SIGTERM"):
        if hasattr(signal, sig_name):
            try:
                signal.signal(getattr(signal, sig_name), _sig)
            except (ValueError, OSError):
                pass

    started = time.time()
    try:
        while not stop["flag"]:
            time.sleep(0.3)
            if args.duration and time.time() - started >= args.duration:
                break
    except KeyboardInterrupt:
        pass
    finally:
        overlay.stop()
        hub.shutdown()
        print("[klv] Остановлено.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())