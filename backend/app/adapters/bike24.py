"""Bike24 store adapter."""

from __future__ import annotations

from urllib.parse import quote_plus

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


@register_adapter("bike24")
class Bike24Adapter(BaseStoreAdapter):
    """Adapter for Bike24 (uses persisted manual session when Akamai blocks headless access)."""

    async def ensure_portugal_context(self, page: Page) -> bool:
        await dismiss_common_cookies(page)

        try:
            text_hit = await page.evaluate(
                """() => {
                    const hdr = document.querySelector('header')?.innerText || '';
                    return /portugal|\\bPT\\b/i.test(hdr);
                }"""
            )
            if text_hit:
                return True
        except Exception:
            pass

        # Attempt selecting Portugal from shipping country selector if present
        for opener in (
            "button[aria-label*='country' i]:visible",
            "button[aria-label*='shipping' i]:visible",
            "[data-testid*='country']:visible",
            "[class*='country-selector']:visible",
        ):
            try:
                loc = page.locator(opener).first
                if await loc.is_visible(timeout=1000):
                    await loc.click(timeout=3000)
                    await page.wait_for_timeout(800)
                    for pt_sel in (
                        "option:has-text('Portugal')",
                        "button:has-text('Portugal'):visible",
                        "a:has-text('Portugal'):visible",
                        "li:has-text('Portugal'):visible",
                    ):
                        pt_loc = page.locator(pt_sel).first
                        if await pt_loc.is_visible(timeout=1000):
                            await pt_loc.click(timeout=3000)
                            await page.wait_for_timeout(1200)
                            return True
            except Exception:
                continue

        return False

    async def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        async with self.browser_manager.open_page(self.store_id) as page:
            url = f"https://www.bike24.com/search-result?searchTerm={quote_plus(query)}"
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(1800)
            await detect_bot_block(page, self.store_id, resp.status if resp else None)
            await self.ensure_portugal_context(page)

            cards = await page.evaluate(
                """() => {
                    const out = [];
                    const seen = new Set();
                    const sels = ['[data-testid*="product"]', 'article', '.product-tile', '[class*="product-card"]'];
                    for (const sel of sels) {
                        for (const node of document.querySelectorAll(sel)) {
                            const txt = (node.innerText || '').trim();
                            const pm = txt.match(/(?:€\\s*\\d+[.,]\\d{2}|\\d+[.,]\\d{2}\\s*€)/);
                            const a = node.querySelector('a[href*="/p"], a[href]');
                            const href = a ? a.href : '';
                            if (!pm || !href || seen.has(href)) continue;
                            seen.add(href);
                            const lines = txt.split('\\n').map(l => l.trim()).filter(Boolean);
                            const title = lines.find(l => l.length > 6 && !/€/.test(l)) || lines[0] || '';
                            out.push({
                                title,
                                price_text: pm[0],
                                url: href,
                                image_url: node.querySelector('img')?.src || '',
                                stock_text: lines.find(l => /stock|available|delivery/i.test(l)) || null,
                            });
                        }
                        if (out.length > 0) break;
                    }
                    return out;
                }"""
            )

            results: list[SearchResult] = []
            for card in cards[:limit]:
                stock_text = card.get("stock_text")
                in_stock = None
                if stock_text:
                    low = stock_text.lower()
                    in_stock = False if "out of stock" in low else ("in stock" in low or "available" in low)
                results.append(
                    SearchResult(
                        store_id=self.store_id,
                        title=card["title"],
                        price_eur=parse_eur_price(card.get("price_text")),
                        in_stock=in_stock,
                        stock_text=stock_text,
                        product_url=card["url"],
                        image_url=card.get("image_url") or None,
                        vat_included_pt=True,
                    )
                )
            return results

    async def get_product_details(self, url: str) -> ProductSnapshot:
        async with self.browser_manager.open_page(self.store_id) as page:
            resp = await page.goto(url, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(1500)
            await detect_bot_block(page, self.store_id, resp.status if resp else None)
            await self.ensure_portugal_context(page)

            ld = await extract_json_ld_product(page)
            fields = parse_json_ld_fields(ld, page.url) if ld else {}
            dom = await page.evaluate(
                """() => {
                    const h1 = document.querySelector('h1')?.innerText?.trim() || '';
                    const ogImg = document.querySelector('meta[property="og:image"]')?.getAttribute('content') || '';
                    const body = document.body?.innerText || '';
                    const lines = body.split('\\n').map(l => l.trim()).filter(Boolean);
                    const priceLine = lines.find(l => /(?:€\\s*\\d+[.,]\\d{2}|\\d+[.,]\\d{2}\\s*€)/.test(l)) || '';
                    const vatLine = lines.find(l => /\\b(vat|mwst|iva)\\b/i.test(l) && l.length < 120) || '';
                    const stockLine = lines.find(l => /in stock|out of stock|ready for dispatch|delivery/i.test(l)) || '';
                    return {h1, ogImg, priceLine, vatLine, stockLine};
                }"""
            )

            return ProductSnapshot(
                store_id=self.store_id,
                product_url=page.url,
                title=fields.get("title") or dom.get("h1") or "Bike24 Product",
                price_eur=fields.get("price_eur") or parse_eur_price(dom.get("priceLine")),
                in_stock=fields.get("in_stock"),
                stock_text=fields.get("stock_text") or dom.get("stockLine") or None,
                image_url=fields.get("image_url") or dom.get("ogImg") or None,
                mpn=fields.get("mpn"),
                variant_label=fields.get("variant_label"),
                variants=fields.get("variants") or [],
                vat_included_pt=True,
                raw_vat_text=dom.get("vatLine") or None,
            )
