"""Zero-dependency Discord webhook notifications for nse-trader (stdlib urllib only)."""

from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request
from collections.abc import Sequence
from datetime import UTC, datetime

logger = logging.getLogger(__name__)

ENV_DISCORD_WEBHOOK = "NSE_DISCORD_WEBHOOK_URL"

COLOR_GREEN = 0x22C55E
COLOR_BLUE = 0x3B82F6
COLOR_AMBER = 0xF59E0B
COLOR_RED = 0xEF4444

_ALLOWED_WEBHOOK_PREFIXES: tuple[str, ...] = (
    "https://discord.com/api/webhooks/",
    "https://discordapp.com/api/webhooks/",
    "https://canary.discord.com/api/webhooks/",
    "https://ptb.discord.com/api/webhooks/",
)


def resolve_discord_webhook(explicit_url: str | None = None) -> str | None:
    """Return a validated Discord webhook URL from CLI flag or environment, or None."""
    raw = (explicit_url or "").strip() or os.environ.get(ENV_DISCORD_WEBHOOK, "").strip()
    if not raw:
        return None
    if not raw.startswith(_ALLOWED_WEBHOOK_PREFIXES):
        raise ValueError(
            "Invalid Discord webhook URL: expected https://discord.com/api/webhooks/..."
        )
    return raw


def build_embed_payload(
    *,
    title: str,
    description: str,
    color: int,
    fields: Sequence[tuple[str, str, bool]] = (),
    footer: str = "nse-trader · Oracle Cloud",
) -> dict[str, object]:
    """Build a Discord webhook JSON payload with a single rich embed."""
    embed_fields: list[dict[str, object]] = []
    for name, value, inline in fields[:25]:
        clean_name = name[:256] or "-"
        clean_val = value[:1024] or "-"
        embed_fields.append({"name": clean_name, "value": clean_val, "inline": inline})

    embed: dict[str, object] = {
        "title": title[:256],
        "description": description[:4096],
        "color": color,
        "fields": embed_fields,
        "footer": {"text": footer[:2048]},
        "timestamp": datetime.now(tz=UTC).replace(microsecond=0).isoformat(),
    }
    return {
        "username": "nse-trader",
        "embeds": [embed],
    }


def send_discord_embed(
    webhook_url: str,
    *,
    title: str,
    description: str,
    color: int,
    fields: Sequence[tuple[str, str, bool]] = (),
    footer: str = "nse-trader · Oracle Cloud",
    timeout_sec: float = 10.0,
) -> bool:
    """POST a rich embed to a Discord webhook. Returns True on HTTP 2xx, False on error."""
    validated = resolve_discord_webhook(webhook_url)
    if validated is None:
        return False

    payload = build_embed_payload(
        title=title,
        description=description,
        color=color,
        fields=fields,
        footer=footer,
    )
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        validated,
        data=body,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "nse-trader/0.1 (+https://github.com/AndrewSahota/nse-trader)",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            status_code = int(getattr(resp, "status", 200))
            if 200 <= status_code < 300:
                return True
            logger.warning("Discord webhook returned unexpected HTTP %d", status_code)
            return False
    except urllib.error.HTTPError as exc:
        logger.warning("Discord webhook HTTP error %d: %s", exc.code, exc.reason)
        return False
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("Discord webhook request failed: %s", exc)
        return False
