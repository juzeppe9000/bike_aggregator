"""Bikeinn (Tradeinn) store adapter."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from playwright.async_api import Page

from app.adapters.base import (
    BaseStoreAdapter,
    ProductSnapshot,
    SearchResult,
    detect_bot_block,
    dismiss_common_cookies,
    extract_json_ld_product,
    parse_eur_price,
    parse_json_ld_fields,
)
from app.adapters.registry import register_adapter

PT_COUNTRY_ID = 159
BIKEINN_STORE_ID_TRADEINN = "4"


def _slugify(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", norm).strip("-").lower()
    return slug or "product"


@register_adapter("bikeinn")
class BikeinnAdapter(BaseStoreAdapter):
    """Adapter for Bikeinn (Tradeinn), using sr.tradeinn.com search and JSON-LD product pages."""

    async def ensure_portugal_context(self, page: Page) -> bool:
        await dismiss_common_cookies(page)

        # Tradeinn uses flag image .../banderas/<country_id>.png where 159 = Portugal
        try:
            bandera_src = await page.evaluate(
                "() => document.querySelector('#js-bandera_pais')?.getAttribute('src') || ''"
            )
            if f"/{PT_COUNTRY_ID}.png" in bandera_src:
                return True
        except Exception:
            pass

        # Attempt normal UI selection if not already set to Portugal (159)
        for opener in ("#div_cargar_paisos:visible", "#paisos_mobile_tienda:visible"):
            try:
                loc = page.locator(opener).first
                if await loc.is_visible(timeout=1000):
                    await loc.click(timeout=3000)
                    await page.wait_for_timeout(800)
                    pt_opt = page.locator("a:has-text('Portugal'):visible, li:has-text('Portugal'):visible").first
                    if await pt_opt.is_visible(timeout=1200):
                        await pt_opt.click(timeout=3000)
                        await page.wait_for_timeout(1200)
                    break
            except Exception:
                continue

        try:
            bandera_src = await page.evaluate(
                "() => document.querySelector('#js-bandera_pais')?.getAttribute('src') || ''"
            )
            if f"/{PT_COUNTRY_ID}.png" in bandera_src:
                return True
        except Exception:
            pass
        return False

    async def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        async with self.browser_manager.open_page(self.store_id) as page:
            resp = await page.goto(self.base_url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(1200)
            await detect_bot_block(page, self.store_id, resp.status if resp else None)
            await self.ensure_portugal_context(page)

            def _build_payload(*, operator: str | None = None, min_match: str | None = None) -> dict[str, Any]:
                multi_match: dict[str, Any] = {
                    "query": query,
                    "type": "cross_fields",
                    "fields": [
                        "marca^3",
                        "model.eng^3",
                        "productes.ref_proveedor^4",
                        "productes.ean^4",
                        "productes.talla^2",
                        "productes.color",
                    ],
                }
                if operator:
                    multi_match["operator"] = operator
                elif min_match:
                    multi_match["minimum_should_match"] = min_match

                return {
                    "from": 0,
                    "size": max(limit * 2, 10),
                    "query": {
                        "bool": {
                            "must": [
                                {
                                    "nested": {
                                        "path": "familias.subfamilias",
                                        "query": {
                                            "terms": {
                                                "familias.subfamilias.id_tienda": [BIKEINN_STORE_ID_TRADEINN]
                                            }
                                        },
                                    }
                                },
                                {"multi_match": multi_match},
                            ],
                            "filter": [
                                {
                                    "nested": {
                                        "path": "productes",
                                        "query": {"term": {"productes.baja": {"value": 0}}},
                                    }
                                },
                            ],
                            "must_not": [{"term": {"paises_prohibidos": str(PT_COUNTRY_ID)}}],
                        }
                    },
                    "_source": {
                        "includes": [
                            "id_modelo",
                            "marca",
                            "model.eng",
                            f"precio_win_{PT_COUNTRY_ID}",
                            "productes.id_producte",
                            "productes.talla",
                            "productes.color",
                            "productes.exist",
                            "productes.stock_reservat",
                            "productes.ref_proveedor",
                            "productes.sellers.stock",
                            "productes.sellers.precios_paises",
                            "image_created",
                        ]
                    },
                }

            async def _fetch_sr(payload: dict[str, Any]) -> list[dict[str, Any]]:
                raw_resp: dict[str, Any] = await page.evaluate(
                    """async (payload) => {
                        const r = await fetch("https://sr.tradeinn.com/", {
                            method: "POST",
                            headers: {"Content-Type": "application/json"},
                            body: JSON.stringify(payload),
                        });
                        if (!r.ok) {
                            return {error_status: r.status};
                        }
                        return await r.json();
                    }""",
                    payload,
                )
                return (raw_resp.get("hits") or {}).get("hits") or []

            # 1) Strict AND across brand + model + MPN/variant so exact matches rank first
            hits = await _fetch_sr(_build_payload(operator="and"))
            # 2) Relaxed 65% minimum_should_match fallback only when strict hits are scarce
            if len(hits) < limit:
                seen_ids = {str(h.get("_id") or (h.get("_source") or {}).get("id_modelo") or "") for h in hits}
                relaxed_hits = await _fetch_sr(_build_payload(min_match="65%"))
                for h in relaxed_hits:
                    hid = str(h.get("_id") or (h.get("_source") or {}).get("id_modelo") or "")
                    if hid and hid not in seen_ids:
                        seen_ids.add(hid)
                        hits.append(h)
            results: list[SearchResult] = []
            for hit in hits:
                src = hit.get("_source") or {}
                id_modelo = str(src.get("id_modelo") or hit.get("_id") or "").strip()
                if not id_modelo:
                    continue
                marca = str(src.get("marca") or "").strip()
                model_name = str((src.get("model") or {}).get("eng") or "").strip()
                title = f"{marca} {model_name}".strip() if marca and not model_name.lower().startswith(marca.lower()) else (model_name or marca)
                if not title:
                    continue

                price = parse_eur_price(src.get(f"precio_win_{PT_COUNTRY_ID}"))
                productes = src.get("productes") or []

                # Determine stock and fallback price from variants/sellers if needed
                in_stock: bool | None = None
                variant_parts: list[str] = []
                mpn: str | None = None
                for p in productes:
                    if mpn is None and p.get("ref_proveedor"):
                        mpn = str(p["ref_proveedor"])
                    talla = str(p.get("talla") or "").strip()
                    color = str(p.get("color") or "").strip()
                    if talla and talla not in variant_parts:
                        variant_parts.append(talla)
                    elif color and color not in variant_parts:
                        variant_parts.append(color)

                    try:
                        avail = int(p.get("exist") or 0) - int(p.get("stock_reservat") or 0)
                        if avail > 0:
                            in_stock = True
                    except (TypeError, ValueError):
                        pass

                    for seller in p.get("sellers") or []:
                        if int(seller.get("stock") or 0) > 0:
                            in_stock = True
                        if price is None:
                            for pp in seller.get("precios_paises") or []:
                                if int(pp.get("id_pais") or 0) == PT_COUNTRY_ID:
                                    price = parse_eur_price(pp.get("precio"))
                                    break

                if in_stock is None and productes:
                    in_stock = False

                slug = _slugify(title)
                product_url = f"https://www.tradeinn.com/bikeinn/en/{slug}/{id_modelo}/p"
                prefix = id_modelo[:5]
                image_url = f"https://www.tradeinn.com/f/{prefix}/{id_modelo}/{slug}.webp"

                results.append(
                    SearchResult(
                        store_id=self.store_id,
                        title=title,
                        price_eur=price,
                        in_stock=in_stock,
                        stock_text="In stock" if in_stock else ("Out of stock" if in_stock is False else None),
                        product_url=product_url,
                        image_url=image_url,
                        variant_label=", ".join(variant_parts[:3]) if variant_parts else None,
                        mpn=mpn,
                        vat_included_pt=True,
                    )
                )
                if len(results) >= limit:
                    break

            return results

    async def get_product_details(self, url: str) -> ProductSnapshot:
        async with self.browser_manager.open_page(self.store_id) as page:
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(1200)
            await detect_bot_block(page, self.store_id, resp.status if resp else None)
            await self.ensure_portugal_context(page)

            ld = await extract_json_ld_product(page)
            fields = parse_json_ld_fields(ld, page.url) if ld else {}

            dom = await page.evaluate(
                """() => {
                    const h1 = document.querySelector('h1')?.innerText?.trim() || '';
                    const ogImg = document.querySelector('meta[property="og:image"]')?.getAttribute('content') || '';
                    const priceText = document.querySelector('#precio_producto, [data-precio], [itemprop="price"]')?.innerText?.trim() || '';
                    const body = document.body?.innerText || '';
                    const vatLine = (body.split('\\n').map(l => l.trim()).find(l => /\\b(vat|iva)\\b/i.test(l) && l.length < 120) || '');
                    const stockLine = (body.split('\\n').map(l => l.trim()).find(l => /in stock|out of stock|available|delivery/i.test(l) && l.length < 100) || '');
                    return {h1, ogImg, priceText, vatLine, stockLine};
                }"""
            )

            title = fields.get("title") or dom.get("h1") or "Bikeinn Product"
            price = fields.get("price_eur") or parse_eur_price(dom.get("priceText"))
            in_stock = fields.get("in_stock")
            stock_text = fields.get("stock_text") or (dom.get("stockLine") or None)

            return ProductSnapshot(
                store_id=self.store_id,
                product_url=page.url,
                title=title,
                price_eur=price,
                in_stock=in_stock,
                stock_text=stock_text,
                image_url=fields.get("image_url") or dom.get("ogImg") or None,
                mpn=fields.get("mpn"),
                variant_label=fields.get("variant_label"),
                variants=fields.get("variants") or [],
                vat_included_pt=True,
                raw_vat_text=dom.get("vatLine") or None,
            )
