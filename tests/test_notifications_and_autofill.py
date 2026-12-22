"""Unit tests for Discord webhook embeds and autonomous --auto-fill paper trading."""

from __future__ import annotations

import urllib.error
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from nse_trader import cli
from nse_trader.brokers import PaperBroker, build_tickets_from_signals
from nse_trader.core.types import DailyBar, MarketId, Side, Signal
from nse_trader.data.yahoo_feed import IntradayQuote
from nse_trader.notifications.discord import (
    COLOR_GREEN,
    ENV_DISCORD_WEBHOOK,
    build_embed_payload,
    resolve_discord_webhook,
    send_discord_embed,
)
from nse_trader.storage.db import Database


class _DummyResponse:
    def __init__(self, status: int = 204) -> None:
        self.status = status

    def __enter__(self) -> _DummyResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class TestDiscordNotifications:
    def test_resolve_webhook_validates_prefix_and_env(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv(ENV_DISCORD_WEBHOOK, raising=False)
        assert resolve_discord_webhook(None) is None

        valid = "https://discord.com/api/webhooks/12345/abcde"
        monkeypatch.setenv(ENV_DISCORD_WEBHOOK, valid)
        assert resolve_discord_webhook() == valid

        with pytest.raises(ValueError, match="Invalid Discord webhook URL"):
            resolve_discord_webhook("https://example.com/hook")

    def test_build_and_send_embed_handles_success_and_http_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        payload = build_embed_payload(
            title="Test",
            description="Hello",
            color=COLOR_GREEN,
            fields=[("Equity", "INR 50,000", True)],
        )
        assert payload["username"] == "nse-trader"
        embeds = payload["embeds"]
        assert isinstance(embeds, list) and len(embeds) == 1

        webhook = "https://discord.com/api/webhooks/999/tok"
        monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=10.0: _DummyResponse(204))
        assert send_discord_embed(webhook, title="Hi", description="OK", color=COLOR_GREEN) is True

        def _fail(req: Any, timeout: float = 10.0) -> Any:
            raise urllib.error.URLError("offline")

        monkeypatch.setattr("urllib.request.urlopen", _fail)
        assert send_discord_embed(webhook, title="Hi", description="OK", color=COLOR_GREEN) is False


class TestAutoFillWatchAndDiscordAlerts:
    def test_auto_fill_enforces_next_day_open_cancels_gap_stop_and_pings_discord(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        db_path = tmp_path / "auto.db"
        with Database(db_path) as db:
            for sym in ("GOOD.NS", "GAPPED.NS"):
                db.upsert_daily_bars(
                    [
                        DailyBar(
                            symbol=sym,
                            market=MarketId.NSE_EQ,
                            trade_date=date(2026, 11, 1) + timedelta(days=i),
                            open=100.0,
                            high=102.0,
                            low=98.0,
                            close=100.0,
                            volume=500_000.0,
                        )
                        for i in range(25)
                    ]
                )
            broker = PaperBroker(db=db, starting_capital=50_000.0)
            sigs = (
                Signal("hv_trend", "GOOD.NS", date(2026, 11, 25), Side.BUY, 94.0, 20.0, "bo"),
                Signal("hv_trend", "GAPPED.NS", date(2026, 11, 25), Side.BUY, 94.0, 10.0, "bo"),
            )
            tickets = build_tickets_from_signals(
                sigs, {"GOOD.NS": 100.0, "GAPPED.NS": 100.0}, 3, broker
            )
            broker.queue_tickets(tickets)

        sent_embeds: list[str] = []
        webhook = "https://discord.com/api/webhooks/111/secret"
        monkeypatch.setattr(
            cli,
            "send_discord_embed",
            lambda url, *, title, **kwargs: (sent_embeds.append(title) or True),
        )

        # Same-day quote (2026-11-25) must NOT fill (zero lookahead!) and sends no spam alert
        monkeypatch.setattr(
            cli,
            "fetch_intraday_quotes",
            lambda syms, interval="5m": {
                "GOOD.NS": IntradayQuote("GOOD.NS", date(2026, 11, 25), 100.0, 101.0, 99.0, 100.5),
                "GAPPED.NS": IntradayQuote(
                    "GAPPED.NS", date(2026, 11, 25), 100.0, 101.0, 99.0, 100.5
                ),
            },
        )
        assert (
            cli.main(
                [
                    "watch",
                    "--db",
                    str(db_path),
                    "--auto-fill",
                    "--discord-webhook",
                    webhook,
                ]
            )
            == 0
        )
        assert sent_embeds == []
        with Database(db_path) as db:
            assert db.get_paper_positions() == {}

        # Next trading day (2026-11-26): GOOD.NS fills at open+slippage, GAPPED.NS cancelled
        monkeypatch.setattr(
            cli,
            "fetch_intraday_quotes",
            lambda syms, interval="5m": {
                "GOOD.NS": IntradayQuote("GOOD.NS", date(2026, 11, 26), 101.0, 103.0, 100.0, 102.0),
                "GAPPED.NS": IntradayQuote(
                    "GAPPED.NS", date(2026, 11, 26), 92.0, 95.0, 91.0, 93.0
                ),
            },
        )
        assert (
            cli.main(
                [
                    "watch",
                    "--db",
                    str(db_path),
                    "--auto-fill",
                    "--discord-webhook",
                    webhook,
                ]
            )
            == 0
        )
        assert len(sent_embeds) == 1
        with Database(db_path) as db:
            positions = db.get_paper_positions()
            assert list(positions.keys()) == ["GOOD.NS"]
            stop = db.get_paper_position_stop("GOOD.NS")
            assert stop is not None and stop.active_stop == pytest.approx(94.0)
            gapped = db.get_paper_order("hv_trend:2026-11-25:GAPPED.NS:BUY")
            assert gapped is not None and gapped.status == "CANCELLED"

        # Next day stop breach (low <= 94.0): auto-exits position and pings Discord!
        monkeypatch.setattr(
            cli,
            "fetch_intraday_quotes",
            lambda syms, interval="5m": {
                "GOOD.NS": IntradayQuote("GOOD.NS", date(2026, 11, 27), 96.0, 97.0, 93.0, 93.5),
            },
        )
        assert (
            cli.main(
                [
                    "watch",
                    "--db",
                    str(db_path),
                    "--auto-fill",
                    "--discord-webhook",
                    webhook,
                ]
            )
            == 0
        )
        assert len(sent_embeds) == 2
        with Database(db_path) as db:
            assert db.get_paper_positions() == {}
            assert db.get_paper_position_stop("GOOD.NS") is None
