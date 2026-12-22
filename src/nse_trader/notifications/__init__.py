"""Notification adapters (Discord webhook embeds, stdlib-only)."""

from nse_trader.notifications.discord import (
    COLOR_AMBER,
    COLOR_BLUE,
    COLOR_GREEN,
    COLOR_RED,
    ENV_DISCORD_WEBHOOK,
    build_embed_payload,
    resolve_discord_webhook,
    send_discord_embed,
)

__all__ = [
    "COLOR_AMBER",
    "COLOR_BLUE",
    "COLOR_GREEN",
    "COLOR_RED",
    "ENV_DISCORD_WEBHOOK",
    "build_embed_payload",
    "resolve_discord_webhook",
    "send_discord_embed",
]
