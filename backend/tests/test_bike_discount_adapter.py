"""Unit tests for BikeDiscountAdapter discounted and 'from' price extraction."""

from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.adapters.bike_discount import (
    _BIKE_DISCOUNT_DETAIL_DOM_JS,
    _BIKE_DISCOUNT_SEARCH_EXTRACT_JS,
    BikeDiscountAdapter,
)
from app.config import ShippingRuleConfig


class _FakeBrowserManager:
    def __init__(self, page: MagicMock) -> None:
        self.page = page

    @asynccontextmanager
    async def open_page(self, store_id: str):
        yield self.page


def _make_adapter(page: MagicMock) -> BikeDiscountAdapter:
    return BikeDiscountAdapter(
        store_id="bike_discount",
        name="Bike-Discount",
        base_url="https://www.bike-discount.de/en",
        shipping_rule=ShippingRuleConfig(),
        browser_manager=_FakeBrowserManager(page),  # type: ignore[arg-type]
    )


async def test_bike_discount_search_handles_discounted_and_from_prices(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = MagicMock()
    page.url = "https://www.bike-discount.de/en/search?search=rockshox"
    resp = MagicMock()
    resp.status = 200
    page.goto = AsyncMock(return_value=resp)
    page.wait_for_timeout = AsyncMock()
    page.evaluate = AsyncMock(
        return_value=[
            {
                "title": "RockShox Metric Coil Spring",
                "price_text": "€ 24.99",
                "is_from": True,
                "url": "https://www.bike-discount.de/en/rockshox-metric-coil-spring",
                "image_url": "https://www.bike-discount.de/media/spring.jpg",
                "stock_text": "In stock",
            },
            {
                "title": "Fox 38 Factory GripX2 Fork",
                "price_text": "1.099,00 €",
                "is_from": False,
                "url": "https://www.bike-discount.de/en/fox-38",
                "image_url": "",
                "stock_text": None,
            },
        ]
    )

    monkeypatch.setattr("app.adapters.bike_discount.detect_bot_block", AsyncMock())
    adapter = _make_adapter(page)
    monkeypatch.setattr(adapter, "ensure_portugal_context", AsyncMock(return_value=True))

    results = await adapter.search("rockshox", limit=5)

    assert page.evaluate.await_args_list[0].args[0] == _BIKE_DISCOUNT_SEARCH_EXTRACT_JS
    assert len(results) == 2
    assert results[0].price_eur == 24.99
    assert results[0].variant_label == "From (multiple options)"
    assert results[0].in_stock is True
    assert results[1].price_eur == 1099.00
    assert results[1].variant_label is None


async def test_bike_discount_get_product_details_uses_non_rrp_dom_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = MagicMock()
    page.url = "https://www.bike-discount.de/en/rockshox-metric-coil-spring"
    resp = MagicMock()
    resp.status = 200
    page.goto = AsyncMock(return_value=resp)
    page.wait_for_timeout = AsyncMock()
    page.evaluate = AsyncMock(
        return_value={
            "h1": "RockShox Metric Coil Spring 151mm",
            "ogImg": "https://www.bike-discount.de/media/spring.jpg",
            "priceLine": "24,99 €",
            "isFrom": False,
            "vatLine": "incl. 23% VAT",
            "stockLine": "In stock",
        }
    )

    monkeypatch.setattr("app.adapters.bike_discount.detect_bot_block", AsyncMock())
    monkeypatch.setattr("app.adapters.bike_discount.extract_json_ld_product", AsyncMock(return_value=None))
    adapter = _make_adapter(page)
    monkeypatch.setattr(adapter, "ensure_portugal_context", AsyncMock(return_value=True))

    snap = await adapter.get_product_details(page.url)

    assert page.evaluate.await_args_list[0].args[0] == _BIKE_DISCOUNT_DETAIL_DOM_JS
    assert snap.title == "RockShox Metric Coil Spring 151mm"
    assert snap.price_eur == 24.99
    assert snap.raw_vat_text == "incl. 23% VAT"
