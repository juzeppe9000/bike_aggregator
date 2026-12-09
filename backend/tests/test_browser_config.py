"""Unit tests for per-store BrowserConfig, profile isolation, launch args, and DB migration."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlmodel import Session

from app.browser.manager import BrowserSessionManager
from app.config import BrowserConfig
from app.db import init_db, resolve_store_browser_config
from app.models import Store


def test_browser_config_defaults_normalization_and_validation() -> None:
    cfg = BrowserConfig()
    assert cfg.engine == "chromium"
    assert cfg.channel is None
    assert cfg.executable_path is None
    assert cfg.headless is True

    normalized = BrowserConfig(engine="firefox", channel="   ", executable_path="", headless=False)
    assert normalized.engine == "firefox"
    assert normalized.channel is None
    assert normalized.executable_path is None
    assert normalized.headless is False

    with pytest.raises(ValidationError):
        BrowserConfig(engine="opera")  # type: ignore[arg-type]


def test_profile_dir_isolation_across_engines_and_binaries(tmp_path: Path) -> None:
    mgr = BrowserSessionManager(profiles_dir=tmp_path)

    default_dir = mgr.profile_dir("bike24", BrowserConfig())
    assert default_dir == tmp_path / "bike24"

    firefox_dir = mgr.profile_dir("bike24", BrowserConfig(engine="firefox"))
    webkit_dir = mgr.profile_dir("bike24", BrowserConfig(engine="webkit"))
    chrome_dir = mgr.profile_dir("bike24", BrowserConfig(engine="chromium", channel="chrome"))
    custom_a = mgr.profile_dir("bike24", BrowserConfig(engine="firefox", executable_path="/tmp/ff-a"))
    custom_b = mgr.profile_dir("bike24", BrowserConfig(engine="firefox", executable_path="/tmp/ff-b"))

    dirs = {default_dir, firefox_dir, webkit_dir, chrome_dir, custom_a, custom_b}
    assert len(dirs) == 6
    assert firefox_dir.name == "bike24__firefox"
    assert chrome_dir.name == "bike24__chromium_chrome"


def test_build_launch_kwargs_channel_executable_and_missing_binary(tmp_path: Path) -> None:
    mgr = BrowserSessionManager(profiles_dir=tmp_path)

    kw_channel = mgr._build_launch_kwargs(
        "bike24",
        BrowserConfig(engine="chromium", channel="chrome", headless=True),
    )
    assert kw_channel["channel"] == "chrome"
    assert "executable_path" not in kw_channel
    assert kw_channel["headless"] is True

    fake_bin = tmp_path / "custom-firefox"
    fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
    kw_exe = mgr._build_launch_kwargs(
        "bike24",
        BrowserConfig(
            engine="firefox",
            channel="ignored-when-exe-set",
            executable_path=str(fake_bin),
            headless=True,
        ),
        headless_override=False,
    )
    assert kw_exe["executable_path"] == str(fake_bin)
    assert "channel" not in kw_exe
    assert kw_exe["headless"] is False

    with pytest.raises(FileNotFoundError):
        mgr._build_launch_kwargs(
            "bike24",
            BrowserConfig(engine="firefox", executable_path=str(tmp_path / "does-not-exist")),
        )


async def test_open_page_and_manual_session_dispatch_configured_engine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_page = MagicMock()
    fake_page.url = "https://www.bike24.com/"
    fake_page.goto = AsyncMock()
    fake_page.bring_to_front = AsyncMock()

    fake_context = MagicMock()
    fake_context.pages = [fake_page]
    fake_context.close = AsyncMock()

    chromium_type = MagicMock()
    chromium_type.launch_persistent_context = AsyncMock(return_value=fake_context)
    firefox_type = MagicMock()
    firefox_type.launch_persistent_context = AsyncMock(return_value=fake_context)
    webkit_type = MagicMock()
    webkit_type.launch_persistent_context = AsyncMock(return_value=fake_context)

    fake_pw = MagicMock()
    fake_pw.chromium = chromium_type
    fake_pw.firefox = firefox_type
    fake_pw.webkit = webkit_type
    fake_pw.stop = AsyncMock()

    class _FakeAsyncPlaywright:
        async def __aenter__(self):
            return fake_pw

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def start(self):
            return fake_pw

    monkeypatch.setattr("app.browser.manager.async_playwright", lambda: _FakeAsyncPlaywright())

    mgr = BrowserSessionManager(
        profiles_dir=tmp_path,
        store_configs={
            "bike24": BrowserConfig(engine="firefox", headless=True),
            "bikeinn": BrowserConfig(engine="webkit", headless=False),
        },
    )

    async with mgr.open_page("bike24") as page:
        assert page is fake_page
    firefox_type.launch_persistent_context.assert_awaited_once()
    assert firefox_type.launch_persistent_context.call_args.kwargs["headless"] is True
    assert "bike24__firefox" in firefox_type.launch_persistent_context.call_args.kwargs["user_data_dir"]

    url = await mgr.start_manual_session("bikeinn", "https://www.tradeinn.com/bikeinn/en")
    assert url == "https://www.bike24.com/"
    webkit_type.launch_persistent_context.assert_awaited_once()
    assert webkit_type.launch_persistent_context.call_args.kwargs["headless"] is False
    await mgr.finish_manual_session("bikeinn")
    chromium_type.launch_persistent_context.assert_not_called()


def test_sqlite_migration_adds_browser_config_column_and_resolves_defaults(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{db_file}")
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                CREATE TABLE stores (
                    id VARCHAR(64) PRIMARY KEY,
                    name VARCHAR NOT NULL,
                    base_url VARCHAR NOT NULL,
                    enabled BOOLEAN NOT NULL DEFAULT 1,
                    pt_confirmed BOOLEAN NOT NULL DEFAULT 0,
                    pt_confirmed_at DATETIME,
                    last_status VARCHAR(32) NOT NULL DEFAULT 'unknown',
                    last_error VARCHAR,
                    shipping_rules_json VARCHAR NOT NULL DEFAULT '{}'
                )
                """
            )
        )
        conn.execute(
            text(
                "INSERT INTO stores (id, name, base_url) VALUES ('bike24', 'Bike24', 'https://www.bike24.com/')"
            )
        )

    init_db(engine)

    with engine.begin() as conn:
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(stores)")).fetchall()}
    assert "browser_config_json" in cols

    with Session(engine) as session:
        store = session.get(Store, "bike24")
        assert store is not None
        assert store.browser_config_json == "{}"
        resolved_default = resolve_store_browser_config(store)
        assert resolved_default.engine == "chromium"

        store.browser_config_json = '{"engine": "firefox", "headless": false}'
        resolved_override = resolve_store_browser_config(store)
        assert resolved_override.engine == "firefox"
        assert resolved_override.headless is False
