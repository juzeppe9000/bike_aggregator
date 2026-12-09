"""Persistent Playwright browser session manager with manual setup support."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from playwright.async_api import BrowserContext, Page, Playwright, async_playwright

from app.config import get_profiles_dir


class ManualSessionActiveError(RuntimeError):
    """Raised when automated scraping is requested while manual setup is open."""


@dataclass
class _ManualSession:
    playwright: Playwright
    context: BrowserContext
    page: Page


class BrowserSessionManager:
    """Manages per-store persistent Chromium profiles and headed manual setup."""

    def __init__(self, profiles_dir: Path | None = None) -> None:
        self._profiles_dir = profiles_dir or get_profiles_dir()
        self._profiles_dir.mkdir(parents=True, exist_ok=True)
        self._locks: dict[str, asyncio.Lock] = {}
        self._manual_sessions: dict[str, _ManualSession] = {}

    def _get_lock(self, store_id: str) -> asyncio.Lock:
        if store_id not in self._locks:
            self._locks[store_id] = asyncio.Lock()
        return self._locks[store_id]

    def profile_dir(self, store_id: str) -> Path:
        path = self._profiles_dir / store_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def is_manual_session_active(self, store_id: str) -> bool:
        return store_id in self._manual_sessions

    @asynccontextmanager
    async def open_page(self, store_id: str) -> AsyncIterator[Page]:
        """Acquire the per-store lock and open a vanilla headless persistent context."""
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
            async with async_playwright() as pw:
                context = await pw.chromium.launch_persistent_context(
                    user_data_dir=str(self.profile_dir(store_id)),
                    headless=True,
                    locale="en-GB",
                    viewport={"width": 1440, "height": 900},
                )
                try:
                    page = context.pages[0] if context.pages else await context.new_page()
                    yield page
                finally:
                    await context.close()

    async def start_manual_session(self, store_id: str, start_url: str) -> str:
        """Open a visible headed Chromium window using the store's persistent profile."""
        if store_id in self._manual_sessions:
            session = self._manual_sessions[store_id]
            try:
                await session.page.bring_to_front()
            except Exception:
                pass
            return session.page.url or start_url

        lock = self._get_lock(store_id)
        async with lock:
            pw = await async_playwright().start()
            try:
                context = await pw.chromium.launch_persistent_context(
                    user_data_dir=str(self.profile_dir(store_id)),
                    headless=False,
                    locale="en-GB",
                    viewport={"width": 1440, "height": 900},
                )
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
