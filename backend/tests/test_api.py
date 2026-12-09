"""FastAPI integration tests using a temporary SQLite DB and mocked store adapters."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.adapters.base import (
    BaseStoreAdapter,
    ProductSnapshot,
    SearchResult,
    StoreBotBlockedError,
)
from app.db import reset_engine
from app.main import create_app


class _FakeOkAdapter(BaseStoreAdapter):
    calls: int = 0

    async def ensure_portugal_context(self, page) -> bool:
        return True

    async def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        type(self).calls += 1
        return [
            SearchResult(
                store_id=self.store_id,
                title=f"{query} ({self.store_id})",
                price_eur=29.99 if self.store_id == "bikeinn" else 31.50,
                in_stock=True,
                stock_text="In stock",
                product_url=f"{self.base_url.rstrip('/')}/item-1",
                mpn="ICNHG70111116",
            )
        ][:limit]

    async def get_product_details(self, url: str) -> ProductSnapshot:
        return ProductSnapshot(
            store_id=self.store_id,
            product_url=url,
            title=f"Refreshed @ {self.store_id}",
            price_eur=27.50,
            in_stock=True,
            stock_text="In stock",
        )


class _FakeBlockedAdapter(BaseStoreAdapter):
    async def ensure_portugal_context(self, page) -> bool:
        return False

    async def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        raise StoreBotBlockedError(self.store_id, status_code=403, vendor="Cloudflare")

    async def get_product_details(self, url: str) -> ProductSnapshot:
        raise StoreBotBlockedError(self.store_id, status_code=403, vendor="Cloudflare")


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    db_file = tmp_path / "test.db"
    profiles = tmp_path / "profiles"
    monkeypatch.setenv("BIKE_AGG_DB_PATH", str(db_file))
    monkeypatch.setenv("BIKE_AGG_PROFILES_DIR", str(profiles))
    reset_engine(db_file)

    app = create_app()
    with TestClient(app) as tc:
        # Swap adapters in registry for deterministic tests
        reg = app.state.registry
        _FakeOkAdapter.calls = 0
        for sid, ad in list(reg._adapters.items()):
            if sid in ("bikeinn", "bike_components"):
                reg._adapters[sid] = _FakeOkAdapter(
                    store_id=sid,
                    name=ad.name,
                    base_url=ad.base_url,
                    shipping_rule=ad.shipping_rule,
                    browser_manager=ad.browser_manager,
                )
            else:
                reg._adapters[sid] = _FakeBlockedAdapter(
                    store_id=sid,
                    name=ad.name,
                    base_url=ad.base_url,
                    shipping_rule=ad.shipping_rule,
                    browser_manager=ad.browser_manager,
                )
        yield tc


def test_health_and_stores(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}

    stores = client.get("/api/stores").json()
    assert len(stores) == 4
    ids = {s["id"] for s in stores}
    assert ids == {"bikeinn", "bike24", "bike_discount", "bike_components"}
    for s in stores:
        assert s["browser_config"]["engine"] == "chromium"
        assert s["browser_config"]["headless"] is True


def test_store_browser_config_patch_and_validation(client: TestClient) -> None:
    resp = client.patch(
        "/api/stores/bike24",
        json={
            "browser_config": {
                "engine": "firefox",
                "channel": "  ",
                "executable_path": None,
                "headless": False,
            }
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["browser_config"] == {
        "engine": "firefox",
        "channel": None,
        "executable_path": None,
        "headless": False,
    }

    stores = {s["id"]: s for s in client.get("/api/stores").json()}
    assert stores["bike24"]["browser_config"]["engine"] == "firefox"
    assert stores["bike24"]["browser_config"]["headless"] is False

    bad = client.patch(
        "/api/stores/bike24",
        json={"browser_config": {"engine": "invalid-engine"}},
    )
    assert bad.status_code == 422

    reset_resp = client.patch("/api/stores/bike24", json={"browser_config": {}})
    assert reset_resp.status_code == 200
    assert reset_resp.json()["browser_config"]["engine"] == "chromium"


def test_search_caching_and_bot_blocked_handling(client: TestClient) -> None:
    r1 = client.post("/api/search", json={"query": "Shimano CN-HG701", "limit": 3})
    assert r1.status_code == 200
    body1 = r1.json()
    by_id = {s["store_id"]: s for s in body1["stores"]}
    assert by_id["bikeinn"]["status"] == "ok"
    assert by_id["bikeinn"]["cached"] is False
    assert by_id["bike_components"]["status"] == "ok"
    assert by_id["bike24"]["status"] == "bot_blocked"
    assert by_id["bike_discount"]["status"] == "bot_blocked"
    calls_after_first = _FakeOkAdapter.calls
    assert calls_after_first == 2

    # Second search uses SQLite cache for ok stores
    r2 = client.post("/api/search", json={"query": "  shimano   cn-hg701 ", "limit": 3})
    assert r2.status_code == 200
    by_id2 = {s["store_id"]: s for s in r2.json()["stores"]}
    assert by_id2["bikeinn"]["cached"] is True
    assert by_id2["bike_components"]["cached"] is True
    assert _FakeOkAdapter.calls == calls_after_first  # no extra adapter calls for cached ok stores

    # Force refresh bypasses cache
    r3 = client.post("/api/search", json={"query": "Shimano CN-HG701", "force_refresh": True})
    assert r3.status_code == 200
    assert _FakeOkAdapter.calls > calls_after_first


def test_empty_search_results_are_not_cached(client: TestClient) -> None:
    reg = client.app.state.registry  # type: ignore[attr-defined]

    class _CountingEmptyAdapter(BaseStoreAdapter):
        calls: int = 0

        async def ensure_portugal_context(self, page) -> bool:
            return True

        async def search(self, query: str, limit: int = 5) -> list[SearchResult]:
            type(self).calls += 1
            return []

        async def get_product_details(self, url: str) -> ProductSnapshot:
            raise NotImplementedError

    ad = reg.get("bike24")
    assert ad is not None
    reg._adapters["bike24"] = _CountingEmptyAdapter(
        store_id="bike24",
        name=ad.name,
        base_url=ad.base_url,
        shipping_rule=ad.shipping_rule,
        browser_manager=ad.browser_manager,
    )

    r1 = client.post(
        "/api/search",
        json={"query": "sram 90 derailleur", "store_ids": ["bike24"]},
    )
    assert r1.status_code == 200
    assert r1.json()["stores"][0]["cached"] is False
    assert r1.json()["stores"][0]["results"] == []
    assert _CountingEmptyAdapter.calls == 1

    r2 = client.post(
        "/api/search",
        json={"query": "sram 90 derailleur", "store_ids": ["bike24"]},
    )
    assert r2.status_code == 200
    assert r2.json()["stores"][0]["cached"] is False
    assert _CountingEmptyAdapter.calls == 2


def test_cart_crud_pin_override_refresh_and_optimize(client: TestClient) -> None:
    c = client.post("/api/carts", json={"name": "Gravel Build", "description": "PT build"}).json()
    cid = c["id"]

    s1 = client.post(
        f"/api/carts/{cid}/slots",
        json={"label": "Chain", "mpn_or_query": "CN-HG701", "quantity": 2},
    ).json()
    slot_id = s1["slots"][0]["id"]

    # Pin offer on bikeinn and manual offer on bike24
    client.put(
        f"/api/carts/{cid}/slots/{slot_id}/offers/bikeinn",
        json={
            "status": "pinned",
            "product_url": "https://www.tradeinn.com/bikeinn/en/chain/123/p",
            "product_title": "Shimano CN-HG701",
            "unit_price_eur": 30.00,
            "in_stock": True,
        },
    )
    client.put(
        f"/api/carts/{cid}/slots/{slot_id}/offers/bike24",
        json={
            "status": "pinned",
            "product_title": "Shimano CN-HG701 (Manual)",
            "unit_price_eur": 24.00,
            "in_stock": True,
        },
    )

    opt1 = client.get(f"/api/carts/{cid}/optimize").json()
    # Bike24: 2*24 + 9.99 = 57.99; Bikeinn: 2*30 + 5.99 = 65.99
    assert opt1["optimal_split"]["stores_used"] == ["bike24"]
    assert opt1["optimal_split"]["turnkey_total_eur"] == 57.99

    # Apply shipping override on bikeinn (€0) -> 60.00 vs 57.99 still bike24, then refresh bikeinn (€27.50 -> 55.00!)
    client.put(
        f"/api/carts/{cid}/shipping-overrides/bikeinn",
        json={"override_shipping_eur": 0.0, "note": "Free promo"},
    )
    ref = client.post(f"/api/carts/{cid}/refresh").json()
    assert ref["updated_count"] == 1

    opt2 = client.get(f"/api/carts/{cid}/optimize").json()
    assert opt2["optimal_split"]["stores_used"] == ["bikeinn"]
    assert opt2["optimal_split"]["turnkey_total_eur"] == 55.00


def test_extension_ingest_search_and_cached_endpoint(client: TestClient) -> None:
    # Ingest Bike24 results directly (even though headless Bike24 adapter is bot_blocked)
    ing = client.post(
        "/api/ingest/search",
        json={
            "store_id": "bike24",
            "query": "Shimano CN-HG701",
            "pt_confirmed": True,
            "results": [
                {
                    "store_id": "bike24",
                    "title": "Shimano Ultegra CN-HG701 Chain 116L",
                    "price_eur": 26.99,
                    "in_stock": True,
                    "stock_text": "In stock",
                    "product_url": "https://www.bike24.com/p2923342.html",
                    "vat_included_pt": True,
                }
            ],
        },
    )
    assert ing.status_code == 200
    assert ing.json()["saved_count"] == 1

    # Pure SQLite cached endpoint returns Bike24 imported result without hitting Playwright
    cached = client.get("/api/search/cached", params={"query": "shimano cn-hg701"}).json()
    by_id = {s["store_id"]: s for s in cached["stores"]}
    assert by_id["bike24"]["status"] == "ok"
    assert by_id["bike24"]["cached"] is True
    assert by_id["bike24"]["results"][0]["price_eur"] == 26.99

    # Subsequent POST /api/search also hits cache for Bike24 instead of calling blocked adapter
    full = client.post("/api/search", json={"query": "Shimano CN-HG701"}).json()
    by_id_full = {s["store_id"]: s for s in full["stores"]}
    assert by_id_full["bike24"]["status"] == "ok"
    assert by_id_full["bike24"]["results"][0]["title"] == "Shimano Ultegra CN-HG701 Chain 116L"


def test_extension_ingest_product_creates_slot_and_pins(client: TestClient) -> None:
    c = client.post("/api/carts", json={"name": "Extension Cart"}).json()
    cid = c["id"]

    res1 = client.post(
        "/api/ingest/product",
        json={
            "store_id": "bike_discount",
            "cart_id": cid,
            "new_slot_label": "GP5000 28mm",
            "quantity": 2,
            "offer": {
                "status": "pinned",
                "product_url": "https://www.bike-discount.de/en/continental-gp5000",
                "product_title": "Continental Grand Prix 5000 28-622",
                "variant_label": "28mm",
                "unit_price_eur": 44.90,
                "in_stock": True,
            },
        },
    )
    assert res1.status_code == 200
    body1 = res1.json()
    assert len(body1["slots"]) == 1
    slot_id = body1["slots"][0]["id"]
    assert body1["slots"][0]["offers"][0]["unit_price_eur"] == 44.90

    # Pin another store into the same existing slot
    res2 = client.post(
        "/api/ingest/product",
        json={
            "store_id": "bike24",
            "cart_id": cid,
            "slot_id": slot_id,
            "offer": {
                "status": "pinned",
                "product_url": "https://www.bike24.com/p2303921.html",
                "product_title": "Continental GP5000 28mm",
                "unit_price_eur": 42.50,
                "in_stock": True,
            },
        },
    )
    assert res2.status_code == 200
    assert len(res2.json()["slots"][0]["offers"]) == 2
