"""Persistent Playwright browser session manager with manual setup support."""

from __future__ import annotations

import asyncio
import hashlib
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from playwright.async_api import BrowserContext, Page, Playwright, async_playwright

from app.config import BrowserConfig, get_profiles_dir


class ManualSessionActiveError(RuntimeError):
    """Raised when automated scraping is requested while manual setup is open."""


@dataclass
class _ManualSession:
    playwright: Playwright
    context: BrowserContext
    page: Page


class BrowserSessionManager:
    """Manages per-store persistent browser profiles and headed manual setup."""

    def __init__(
        self,
        profiles_dir: Path | None = None,
        store_configs: dict[str, BrowserConfig] | None = None,
    ) -> None:
        self._profiles_dir = profiles_dir or get_profiles_dir()
        self._profiles_dir.mkdir(parents=True, exist_ok=True)
        self._locks: dict[str, asyncio.Lock] = {}
        self._manual_sessions: dict[str, _ManualSession] = {}
        self._store_configs: dict[str, BrowserConfig] = dict(store_configs or {})

    def set_store_config(self, store_id: str, config: BrowserConfig) -> None:
        self._store_configs[store_id] = config

    def get_store_config(self, store_id: str) -> BrowserConfig:
        return self._store_configs.get(store_id, BrowserConfig())

    def _get_lock(self, store_id: str) -> asyncio.Lock:
        if store_id not in self._locks:
            self._locks[store_id] = asyncio.Lock()
        return self._locks[store_id]

    def profile_dir(self, store_id: str, config: BrowserConfig | None = None) -> Path:
        cfg = config or self.get_store_config(store_id)
        if cfg.engine == "chromium" and not cfg.channel and not cfg.executable_path:
            path = self._profiles_dir / store_id
        else:
            if cfg.executable_path:
                digest = hashlib.sha1(cfg.executable_path.encode("utf-8")).hexdigest()[:8]
                key = f"{cfg.engine}_custom_{digest}"
            elif cfg.channel:
                safe_channel = re.sub(r"[^a-zA-Z0-9_-]+", "_", cfg.channel)
                key = f"{cfg.engine}_{safe_channel}"
            else:
                key = cfg.engine
            path = self._profiles_dir / f"{store_id}__{key}"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _build_launch_kwargs(
        self,
        store_id: str,
        cfg: BrowserConfig,
        *,
        headless_override: bool | None = None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "user_data_dir": str(self.profile_dir(store_id, cfg)),
            "headless": cfg.headless if headless_override is None else headless_override,
            "locale": "en-GB",
            "viewport": {"width": 1440, "height": 900},
        }
        if cfg.executable_path:
            exe = Path(cfg.executable_path).expanduser()
            if not exe.exists():
                raise FileNotFoundError(
                    f"Configured browser executable for '{store_id}' not found: {exe}"
                )
            kwargs["executable_path"] = str(exe)
        elif cfg.channel:
            kwargs["channel"] = cfg.channel
        return kwargs

    def is_manual_session_active(self, store_id: str) -> bool:
        return store_id in self._manual_sessions

    @asynccontextmanager
    async def open_page(self, store_id: str) -> AsyncIterator[Page]:
        """Acquire the per-store lock and open a persistent context using the store's configured browser."""
        if self.is_manual_session_active(store_id):
            raise ManualSessionActiveError(
                f"Manual setup browser is currently open for '{store_id}'. Finish setup first."
            )

        lock = self._get_lock(store_id)
        async with lock:
            if self.is_manual_session_active(store_id):
                raise ManualSessionActiveError(
                    f"Manual setup browser is currently open for '{store_id}'. Finish setup first."
                )
            cfg = self.get_store_config(store_id)
            launch_kwargs = self._build_launch_kwargs(store_id, cfg)
            async with async_playwright() as pw:
                browser_type = getattr(pw, cfg.engine)
                context = await browser_type.launch_persistent_context(**launch_kwargs)
                try:
                    page = context.pages[0] if context.pages else await context.new_page()
                    yield page
                finally:
                    await context.close()

    async def start_manual_session(self, store_id: str, start_url: str) -> str:
        """Open a visible headed window using the store's configured browser and persistent profile."""
        if store_id in self._manual_sessions:
            session = self._manual_sessions[store_id]
            try:
                await session.page.bring_to_front()
            except Exception:
                pass
            return session.page.url or start_url

        lock = self._get_lock(store_id)
        async with lock:
            cfg = self.get_store_config(store_id)
            launch_kwargs = self._build_launch_kwargs(store_id, cfg, headless_override=False)
            pw = await async_playwright().start()
            try:
                browser_type = getattr(pw, cfg.engine)
                context = await browser_type.launch_persistent_context(**launch_kwargs)
                page = context.pages[0] if context.pages else await context.new_page()
                try:
                    await page.goto(start_url, wait_until="domcontentloaded", timeout=30000)
                except Exception:
                    # Leave the visible window open on whatever URL loaded so the user can interact
                    pass
                self._manual_sessions[store_id] = _ManualSession(
                    playwright=pw,
                    context=context,
                    page=page,
                )
                return page.url or start_url
            except Exception:
                await pw.stop()
                raise

    async def finish_manual_session(self, store_id: str) -> bool:
        """Close the visible manual setup window so persistent cookies/state flush to disk."""
        session = self._manual_sessions.pop(store_id, None)
        if session is None:
            return False
        try:
            await session.context.close()
        finally:
            await session.playwright.stop()
        return True

    async def close_all(self) -> None:
        for store_id in list(self._manual_sessions.keys()):
            try:
                await self.finish_manual_session(store_id)
            except Exception:
                pass
