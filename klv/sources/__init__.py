"""Источники событий эфира."""

from .base import Source
from .demo import DemoSource
from .tiktok import TikTokSource
from .twitch import TwitchSource

REGISTRY = {"tiktok": TikTokSource, "twitch": TwitchSource, "demo": DemoSource}

__all__ = ["Source", "DemoSource", "TikTokSource", "TwitchSource", "REGISTRY"]
