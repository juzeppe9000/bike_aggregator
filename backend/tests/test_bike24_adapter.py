"""Unit tests for Bike24Adapter search, wait logic, price parsing, and single-product fallback."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.adapters.bike24 import _BIKE24_SEARCH_WAIT_SELECTOR, Bike24Adapter
from app.config import ShippingRuleConfig


class _FakeBrowserManager:
    def __init__(self, page: MagicMock) -> None:
        self.page = page

    @asynccontextmanager
    async def open_page(self, store_id: str):
        yield self.page


def _make_adapter(page: MagicMock) -> Bike24Adapter:
    return Bike24Adapter(
        store_id="bike24",
        name="Bike24",
        base_url="https://www.bike24.com/",
        shipping_rule=ShippingRuleConfig(),
        browser_manager=_FakeBrowserManager(page),  # type: ignore[arg-type]
    )


async def test_bike24_search_uses_percent20_waits_and_parses_thousands_price(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = MagicMock()
    page.url = "https://www.bike24.com/search-result?searchTerm=Shimano%20CN-HG701"
    resp = MagicMock()
    resp.status = 200
    page.goto = AsyncMock(return_value=resp)
    page.wait_for_selector = AsyncMock()
    page.wait_for_load_state = AsyncMock()
    page.evaluate = AsyncMock(
        return_value=[
            {
                "title": "Shimano Ultegra / XT CN-HG701 Chain 11-speed",
                "price_text": "26,99 €",
                "url": "https://www.bike24.com/p2923342.html",
                "image_url": "https://images.bike24.com/chain.jpg",
                "stock_text": "In stock",
            },
            {
                "title": "Carbon Wheelset",
                "price_text": "1.299,00 €",
                "url": "https://www.bike24.com/p2999999.html",
                "image_url": "",
                "stock_text": "Out of stock",
            },
        ]
    )

    detect_mock = AsyncMock()
    monkeypatch.setattr("app.adapters.bike24.detect_bot_block", detect_mock)

    adapter = _make_adapter(page)
    ensure_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(adapter, "ensure_portugal_context", ensure_mock)

    results = await adapter.search("  Shimano CN-HG701  ", limit=5)

    page.goto.assert_awaited_once_with(
        "https://www.bike24.com/search-result?searchTerm=Shimano%20CN-HG701",
        wait_until="domcontentloaded",
        timeout=30000,
    )
    assert page.wait_for_selector.await_count >= 1
    assert page.wait_for_selector.await_args_list[0].args[0] == _BIKE24_SEARCH_WAIT_SELECTOR
    detect_mock.assert_awaited_once_with(page, "bike24", 200)
    ensure_mock.assert_awaited_once_with(page)

    assert len(results) == 2
    assert results[0].title == "Shimano Ultegra / XT CN-HG701 Chain 11-speed"
    assert results[0].price_eur == 26.99
    assert results[0].in_stock is True
    assert results[0].product_url == "https://www.bike24.com/p2923342.html"
    assert results[1].price_eur == 1299.00
    assert results[1].in_stock is False


async def test_bike24_search_single_product_redirect_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = MagicMock()
    page.url = "https://www.bike24.com/p2923342.html"
    resp = MagicMock()
    resp.status = 200
    page.goto = AsyncMock(return_value=resp)
    page.wait_for_selector = AsyncMock()
    page.wait_for_load_state = AsyncMock()
    page.evaluate = AsyncMock(
        side_effect=[
            [],  # _BIKE24_SEARCH_EXTRACT_JS returns empty on product page
            {
                "h1": "Shimano CN-HG701-11 Chain",
                "ogImg": "https://images.bike24.com/p2923342.jpg",
                "priceLine": "27,49 €",
                "stockLine": "In stock",
            },
        ]
    )

    monkeypatch.setattr("app.adapters.bike24.detect_bot_block", AsyncMock())
    monkeypatch.setattr(
        "app.adapters.bike24.extract_json_ld_product",
        AsyncMock(
            return_value={
                "@type": "Product",
                "name": "Shimano CN-HG701-11 Chain - 116 Links",
                "mpn": "ICNHG70111116",
                "image": "https://images.bike24.com/p2923342.jpg",
                "offers": {
                    "@type": "Offer",
                    "price": "27.49",
                    "availability": "https://schema.org/InStock",
                },
            }
        ),
    )

    adapter = _make_adapter(page)
    monkeypatch.setattr(adapter, "ensure_portugal_context", AsyncMock(return_value=True))

    results = await adapter.search("ICNHG70111116", limit=5)

    assert len(results) == 1
    assert results[0].title == "Shimano CN-HG701-11 Chain - 116 Links"
    assert results[0].price_eur == 27.49
    assert results[0].in_stock is True
    assert results[0].mpn == "ICNHG70111116"
    assert results[0].product_url == "https://www.bike24.com/p2923342.html"


async def test_bike24_search_logs_diagnostics_when_empty(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    page = MagicMock()
    page.url = "https://www.bike24.com/search-result?searchTerm=nonexistent"
    resp = MagicMock()
    resp.status = 200
    page.goto = AsyncMock(return_value=resp)
    page.wait_for_selector = AsyncMock(side_effect=TimeoutError("timeout"))
    page.wait_for_load_state = AsyncMock(side_effect=TimeoutError("timeout"))
    page.title = AsyncMock(return_value="Search Result | Bike24")
    page.evaluate = AsyncMock(
        side_effect=[
            [],  # _BIKE24_SEARCH_EXTRACT_JS
            {"p_links": 0, "total_links": 42},  # diagnostic summary
        ]
    )

    monkeypatch.setattr("app.adapters.bike24.detect_bot_block", AsyncMock())
    adapter = _make_adapter(page)
    monkeypatch.setattr(adapter, "ensure_portugal_context", AsyncMock(return_value=False))

    with caplog.at_level(logging.WARNING, logger="app.adapters.bike24"):
        results = await adapter.search("nonexistent", limit=5)

    assert results == []
    assert any("Bike24 search returned 0 results" in rec.message for rec in caplog.records)
