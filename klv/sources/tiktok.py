"""Источник TikTok LIVE.

Работает через открытую библиотеку TikTokLive (подключение к эфиру по нику,
без API-ключей и без входа в аккаунт). Библиотека асинхронная, поэтому живёт
в собственном потоке с собственным циклом событий.
"""

from __future__ import annotations

import asyncio
from typing import Optional

from ..model import Event, CHAT, GIFT, LIKE, FOLLOW, JOIN, SUBSCRIBE, SHARE
from .base import Source, EventFn, StatusFn


class TikTokSource(Source):
    name = "tiktok"
    title = "TikTok LIVE"

    def __init__(self, channel: str, on_event: EventFn, on_status: Optional[StatusFn] = None) -> None:
        super().__init__(self.clean_channel(channel), on_event, on_status)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._client = None

    def run(self) -> None:
        if not self.channel:
            self.on_status("error", "Не указан ник стримера")
            return
        try:
            from TikTokLive import TikTokLiveClient
            from TikTokLive.events import (
                CommentEvent,
                ConnectEvent,
                DisconnectEvent,
                FollowEvent,
                GiftEvent,
                JoinEvent,
                LikeEvent,
                ShareEvent,
                SubscribeEvent,
            )
        except ImportError as exc:
            self.on_status("error", f"Не установлена библиотека TikTokLive: {exc}")
            return

        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        client = TikTokLiveClient(unique_id=self.channel)
        self._client = client

        def user_of(evt) -> tuple:
            user = getattr(evt, "user", None)
            if user is None:
                return "", "", ""
            nick = getattr(user, "nickname", "") or getattr(user, "display_id", "") or "зритель"
            uid = str(getattr(user, "display_id", "") or getattr(user, "id", "") or nick)
            avatar = ""
            av = getattr(user, "avatar_thumb", None)
            if av is not None:
                urls = getattr(av, "url_list", None) or []
                if urls:
                    avatar = urls[0]
            return nick, uid, avatar

        @client.on(ConnectEvent)
        async def _connect(evt):
            self.connected = True
            self.on_status("connected", f"TikTok @{self.channel} — в эфире")

        @client.on(DisconnectEvent)
        async def _disconnect(evt):
            self.connected = False
            self.on_status("offline", "Эфир TikTok завершён")

        @client.on(CommentEvent)
        async def _comment(evt):
            nick, uid, avatar = user_of(evt)
            text = getattr(evt, "content", "") or getattr(evt, "comment", "") or ""
            self.on_event(
                Event(kind=CHAT, platform="tiktok", user=nick, user_id=uid, text=text, avatar=avatar)
            )

        @client.on(GiftEvent)
        async def _gift(evt):
            # Стримящиеся подарки шлются пачками; озвучиваем финальный пакет.
            gift = getattr(evt, "gift", None)
            combo = bool(getattr(gift, "combo", True))
            if combo and not getattr(evt, "repeat_end", False):
                return
            nick, uid, avatar = user_of(evt)
            count = int(getattr(evt, "repeat_count", 1) or 1)
            diamonds = int(getattr(gift, "diamond_count", 0) or 0) * count
            self.on_event(
                Event(
                    kind=GIFT,
                    platform="tiktok",
                    user=nick,
                    user_id=uid,
                    avatar=avatar,
                    gift_name=getattr(gift, "name", "") or "подарок",
                    gift_count=count,
                    diamonds=diamonds,
                    extra={"gift_id": str(getattr(gift, "id", ""))},
                )
            )

        @client.on(LikeEvent)
        async def _like(evt):
            nick, uid, avatar = user_of(evt)
            self.on_event(
                Event(
                    kind=LIKE,
                    platform="tiktok",
                    user=nick,
                    user_id=uid,
                    avatar=avatar,
                    likes=int(getattr(evt, "count", 1) or 1),
                    total_likes=int(getattr(evt, "total", 0) or 0),
                )
            )

        @client.on(FollowEvent)
        async def _follow(evt):
            nick, uid, avatar = user_of(evt)
            self.on_event(Event(kind=FOLLOW, platform="tiktok", user=nick, user_id=uid, avatar=avatar))

        @client.on(JoinEvent)
        async def _join(evt):
            nick, uid, avatar = user_of(evt)
            self.on_event(Event(kind=JOIN, platform="tiktok", user=nick, user_id=uid, avatar=avatar))

        @client.on(ShareEvent)
        async def _share(evt):
            nick, uid, avatar = user_of(evt)
            self.on_event(Event(kind=SHARE, platform="tiktok", user=nick, user_id=uid, avatar=avatar))

        @client.on(SubscribeEvent)
        async def _sub(evt):
            nick, uid, avatar = user_of(evt)
            self.on_event(Event(kind=SUBSCRIBE, platform="tiktok", user=nick, user_id=uid, avatar=avatar))

        async def main():
            self.on_status("connecting", f"Подключаюсь к @{self.channel}…")
            try:
                await client.connect()
            except Exception as exc:
                self.on_status("error", self._explain(exc))
                return
            # держим соединение, пока не нажали «Отключить»
            while not self._stop.is_set():
                await asyncio.sleep(0.25)
            try:
                await client.disconnect()
            except Exception:
                pass

        try:
            loop.run_until_complete(main())
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            loop.close()
            self._loop = None

    @staticmethod
    def _explain(exc: Exception) -> str:
        text = str(exc)
        low = text.lower()
        if "not live" in low or "offline" in low or "hostnotfound" in low:
            return "Стример сейчас не в эфире (или ник указан неверно)"
        if "rate" in low or "429" in low:
            return "TikTok временно ограничил запросы — попробуйте через минуту"
        if "timeout" in low or "connect" in low:
            return "Нет связи с TikTok — проверьте интернет"
        return f"TikTok: {text}"

    def shutdown(self) -> None:
        self._stop.set()